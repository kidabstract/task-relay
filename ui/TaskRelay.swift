// Task Relay: a small window over the taskrelay command-line tool.
// Everything goes through the CLI; this app never reads or writes files in ~/.taskrelay itself.
import AppKit
import Combine
import SwiftUI

func checkInMessage(_ name: String) -> String {
    "\(name), read the unacknowledged notices in ~/.taskrelay/queue/ following ~/.taskrelay/DOT_README.md, "
        + "tell me what needs my attention, and create the acknowledgement file for each."
}

// MARK: - Command-line tool

struct CLIResult {
    let code: Int32
    let out: String
    let err: String

    var message: String {
        let text = err.trimmingCharacters(in: .whitespacesAndNewlines)
        if !text.isEmpty { return text }
        let fallback = out.trimmingCharacters(in: .whitespacesAndNewlines)
        return fallback.isEmpty ? "The Task Relay tool stopped with an error (code \(code))." : fallback
    }
}

struct CLIError: LocalizedError {
    let errorDescription: String?
}

enum CLI {
    static let python = "/usr/bin/python3"
    static let tool = NSHomeDirectory() + "/.taskrelay/bin/taskrelay"

    /// Runs the tool and waits for it. The environment is inherited, so TASKRELAY_* overrides apply.
    static func run(_ args: [String]) -> CLIResult {
        guard FileManager.default.isReadableFile(atPath: tool) else {
            return CLIResult(code: 127, out: "", err: "The Task Relay tool is missing. Expected it at ~/.taskrelay/bin/taskrelay.")
        }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: python)
        process.arguments = [tool] + args
        process.standardInput = FileHandle.nullDevice
        let outPipe = Pipe(), errPipe = Pipe()
        process.standardOutput = outPipe
        process.standardError = errPipe
        do {
            try process.run()
        } catch {
            return CLIResult(code: 127, out: "", err: "Could not start the Task Relay tool: \(error.localizedDescription)")
        }
        var errData = Data()
        let errDone = DispatchSemaphore(value: 0)
        DispatchQueue.global().async {
            errData = errPipe.fileHandleForReading.readDataToEndOfFile()
            errDone.signal()
        }
        let outData = outPipe.fileHandleForReading.readDataToEndOfFile()
        errDone.wait()
        process.waitUntilExit()
        return CLIResult(code: process.terminationStatus,
                         out: String(decoding: outData, as: UTF8.self),
                         err: String(decoding: errData, as: UTF8.self))
    }

    static func json<T: Decodable>(_ type: T.Type, _ args: [String]) throws -> T {
        let result = run(args + ["--json"])
        guard result.code == 0 else { throw CLIError(errorDescription: result.message) }
        do {
            return try JSONDecoder().decode(type, from: Data(result.out.utf8))
        } catch {
            throw CLIError(errorDescription: "Could not understand the Task Relay tool's answer to \"\(args.first ?? "")\".")
        }
    }
}

// MARK: - Data

struct Chat: Identifiable, Decodable, Equatable {
    let app: String
    let chatID: String
    var name: String
    var folder: String
    var status: String
    var updated: String?
    var watched: Bool

    enum CodingKeys: String, CodingKey {
        case app, name, folder, status, updated, watched
        case chatID = "id"
    }

    var id: String { app + ":" + chatID }
    var title: String { name.isEmpty ? "Untitled" : name }
    var shortID: String { chatID.count > 16 ? "\(chatID.prefix(8))…\(chatID.suffix(6))" : chatID }
    var folderName: String { folder.isEmpty ? "" : (folder as NSString).lastPathComponent }
    var activity: String? {
        switch status {
        case "busy": return "Working now"
        case "idle": return "Idle"
        case "not open": return "Not open"
        default: return nil
        }
    }

    func matches(_ query: String) -> Bool {
        query.isEmpty || [title, folder, chatID].contains { $0.localizedCaseInsensitiveContains(query) }
    }
}

struct Watch: Decodable {
    let app: String
    let id: String
    let name: String
    let folder: String
}

struct Status: Decodable, Equatable {
    let watched: Int
    let queue: Int
    let unacknowledged: Int
    let lastAck: String?
    let outbox: Int?
    let lastSent: String?
    let gaveUp: Int?
    let assistant: String?
    let imessage: String
    let detail: String?

    enum CodingKeys: String, CodingKey {
        case watched, queue, unacknowledged, imessage, detail, outbox, assistant, gaveUp = "gave_up"
        case lastSent = "last_sent"
        case lastAck = "last_ack"
    }
}

struct Snapshot {
    let chats: [Chat]
    let status: Status

    static func load() throws -> Snapshot {
        var chats = try CLI.json([Chat].self, ["recent", "-n", "200"])
        let watches = try CLI.json([Watch].self, ["list"])
        let status = try CLI.json(Status.self, ["status"])
        // Watched chats too old to be in the recent list still need a row so they can be turned off.
        let known = Set(chats.map(\.id))
        for w in watches where !known.contains(w.app + ":" + w.id) {
            chats.append(Chat(app: w.app, chatID: w.id, name: w.name, folder: w.folder, status: "", updated: nil, watched: true))
        }
        return Snapshot(chats: chats, status: status)
    }
}

// MARK: - Model

@MainActor
final class Model: ObservableObject {
    @Published var chats: [Chat] = []
    @Published var status: Status?
    @Published var loadError: String?
    @Published var alertMessage: String?
    @Published var busy: Set<String> = []
    @Published var loading = false
    @Published var loadedOnce = false

    private var generation = 0
    private var refreshing = false

    func refresh() {
        guard !refreshing, busy.isEmpty else { return }
        refreshing = true
        loading = true
        let started = generation
        Task {
            let result = await Task.detached { Result { try Snapshot.load() } }.value
            refreshing = false
            loading = false
            // A switch was flipped while this was loading: the answer may be out of date, so ask again.
            guard started == generation else { return refresh() }
            switch result {
            case .success(let snapshot):
                if chats != snapshot.chats { chats = snapshot.chats }
                if status != snapshot.status { status = snapshot.status }
                loadError = nil
                loadedOnce = true
            case .failure(let error):
                loadError = error.localizedDescription
            }
        }
    }

    func setWatched(_ chat: Chat, _ on: Bool) {
        guard !busy.contains(chat.id), chat.watched != on else { return }
        if let i = chats.firstIndex(where: { $0.id == chat.id }) { chats[i].watched = on }
        change([on ? "on" : "off", chat.chatID, "--app", chat.app], marking: [chat.id])
    }

    func turnAllOff() {
        change(["off", "all"], marking: Set(chats.filter(\.watched).map(\.id)).union(["all"]))
    }

    private func change(_ args: [String], marking keys: Set<String>) {
        generation += 1
        busy.formUnion(keys)
        Task {
            let result = await Task.detached { CLI.run(args) }.value
            busy.subtract(keys)
            if result.code != 0 { alertMessage = result.message }
            refresh()
        }
    }
}

// MARK: - Views

struct ContentView: View {
    @StateObject private var model = Model()
    @State private var search = ""
    @State private var watchedOnly = false
    @State private var confirmAllOff = false
    @State private var copied = false

    private let timer = Timer.publish(every: 10, on: .main, in: .common).autoconnect()
    private let sections = [("claude", "Claude Code"), ("codex", "Codex"), ("opencode", "OpenCode")]

    var body: some View {
        VStack(spacing: 0) {
            header
            Divider()
            controls
            Divider()
            chatList
            Divider()
            footer
        }
        .frame(minWidth: 560, minHeight: 480)
        .onAppear { model.refresh() }
        .onReceive(timer) { _ in model.refresh() }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            model.refresh()
        }
        .alert("That didn't work", isPresented: Binding(get: { model.alertMessage != nil },
                                                       set: { if !$0 { model.alertMessage = nil } })) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(model.alertMessage ?? "")
        }
        .confirmationDialog("Turn off every watched chat?", isPresented: $confirmAllOff) {
            Button("Turn all off", role: .destructive) { model.turnAllOff() }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("\(assistantName) will stop getting notices from all chats. Any notices still waiting to be sent are deleted.")
        }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Text(watchingText).font(.title2.weight(.semibold))
                Spacer()
                if model.loading { ProgressView().controlSize(.small) }
            }
            if let s = model.status {
                Text("Texts waiting to send: \(s.outbox ?? 0)")
                    .foregroundStyle((s.outbox ?? 0) > 0 ? Color.orange : Color.primary)
                Text("Last text handed to Messages: \(lastChecked(s.lastSent))")
                if let g = s.gaveUp, g > 0 {
                    Label("\(g) text(s) could not be sent in the last 7 days", systemImage: "exclamationmark.triangle.fill")
                        .foregroundStyle(.red)
                }
                Text("Saved notices on this Mac: \(s.queue) · not manually acknowledged: \(s.unacknowledged)")
                    .foregroundStyle(.secondary)
                Text("Task Relay can't see whether \(assistantName) replied. Check your chat with \(assistantName) for that.")
                    .font(.caption).foregroundStyle(.secondary)
            } else {
                Text(model.loadError == nil ? "Loading…" : "Could not load your chats.").foregroundStyle(.secondary)
            }
            if let error = model.loadError {
                Label(error, systemImage: "exclamationmark.triangle.fill")
                    .foregroundStyle(.red)
                    .textSelection(.enabled)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
    }

    private var controls: some View {
        HStack(spacing: 12) {
            HStack(spacing: 6) {
                Image(systemName: "magnifyingglass").foregroundStyle(.secondary)
                TextField("Search by name, folder, or ID", text: $search).textFieldStyle(.plain)
                if !search.isEmpty {
                    Button { search = "" } label: { Image(systemName: "xmark.circle.fill") }
                        .buttonStyle(.plain)
                        .foregroundStyle(.secondary)
                        .help("Clear search")
                }
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 5)
            .background(RoundedRectangle(cornerRadius: 7).fill(Color(nsColor: .textBackgroundColor)))
            .overlay(RoundedRectangle(cornerRadius: 7).stroke(Color(nsColor: .separatorColor)))
            Toggle("Watched only", isOn: $watchedOnly).toggleStyle(.checkbox)
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 8)
    }

    private var chatList: some View {
        ScrollView {
            LazyVStack(alignment: .leading, spacing: 0, pinnedViews: [.sectionHeaders]) {
                ForEach(sections, id: \.0) { app, label in
                    let rows = visible(app)
                    Section {
                        if rows.isEmpty {
                            Text(emptyText).foregroundStyle(.secondary).padding(.horizontal, 16).padding(.vertical, 8)
                        }
                        ForEach(rows) { chat in
                            ChatRow(chat: chat, busy: model.busy.contains(chat.id), assistantName: assistantName) { model.setWatched(chat, $0) }
                            Divider().padding(.leading, 16)
                        }
                    } header: {
                        Text("\(label) (\(rows.count))")
                            .font(.headline)
                            .foregroundStyle(.secondary)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .padding(.horizontal, 16)
                            .padding(.vertical, 6)
                            .background(.bar)
                    }
                }
            }
        }
        .background(Color(nsColor: .textBackgroundColor))
    }

    private var footer: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("New chats start Off. Turning a chat off deletes its waiting notices, including any not yet sent or read.")
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                Button("Refresh") { model.refresh() }
                    .keyboardShortcut("r")
                Button("Turn all off") { confirmAllOff = true }
                    .disabled(!model.chats.contains(where: \.watched) || !model.busy.isEmpty)
                Spacer()
                if copied {
                    Label("Copied", systemImage: "checkmark.circle.fill").foregroundStyle(.green)
                }
                Button("Copy message for \(assistantName)", action: copyMessage)
                    .help("Copies a ready-made message asking \(assistantName) to read your notices. Paste it into your chat with \(assistantName).")
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
    }

    private var assistantName: String {
        let n = model.status?.assistant?.trimmingCharacters(in: .whitespaces) ?? ""
        return n.isEmpty ? "your assistant" : n
    }

    private var watchingText: String {
        guard let n = model.status?.watched else { return "Task Relay" }
        return n == 1 ? "Watching 1 chat" : "Watching \(n) chats"
    }

    private var emptyText: String {
        if !model.loadedOnce { return model.loadError == nil ? "Loading…" : "Nothing to show." }
        if !search.isEmpty { return "No chats match your search." }
        return watchedOnly ? "No watched chats here." : "No recent chats."
    }

    private func visible(_ app: String) -> [Chat] {
        let query = search.trimmingCharacters(in: .whitespaces)
        return model.chats.filter { $0.app == app && (!watchedOnly || $0.watched) && $0.matches(query) }
    }

    private func lastChecked(_ iso: String?) -> String {
        guard let iso, let date = ISO8601DateFormatter().date(from: iso) else { return "never" }
        let f = DateFormatter()
        f.dateStyle = .medium
        f.timeStyle = .short
        f.doesRelativeDateFormatting = true
        return f.string(from: date)
    }

    private func copyMessage() {
        copyToClipboard(checkInMessage(assistantName))
        copied = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { copied = false }
    }
}

struct ChatRow: View {
    let chat: Chat
    let busy: Bool
    let assistantName: String
    let setWatched: (Bool) -> Void

    var body: some View {
        HStack(spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(chat.title)
                        .fontWeight(chat.watched ? .semibold : .regular)
                        .foregroundStyle(chat.name.isEmpty ? .secondary : .primary)
                        .lineLimit(1)
                    if chat.watched {
                        Text("Watched")
                            .font(.caption2.weight(.semibold))
                            .foregroundStyle(.white)
                            .padding(.horizontal, 6)
                            .padding(.vertical, 1)
                            .background(Capsule().fill(Color.green))
                            .fixedSize()
                    }
                }
                HStack(spacing: 6) {
                    if !chat.folderName.isEmpty {
                        Label(chat.folderName, systemImage: "folder").lineLimit(1).help(chat.folder)
                    }
                    Text("ID \(chat.shortID)").monospaced().help(chat.chatID)
                }
                .font(.caption)
                .foregroundStyle(.secondary)
            }
            Spacer(minLength: 8)
            if let activity = chat.activity {
                Text(activity)
                    .font(.caption)
                    .foregroundStyle(chat.status == "busy" ? Color.orange : Color.secondary)
            }
            if busy { ProgressView().controlSize(.small) }
            Text(chat.watched ? "On" : "Off")
                .fontWeight(chat.watched ? .bold : .regular)
                .foregroundStyle(chat.watched ? Color.green : Color.secondary)
                .frame(width: 28, alignment: .trailing)
            Toggle(chat.watched ? "On" : "Off", isOn: Binding(get: { chat.watched }, set: setWatched))
                .toggleStyle(OnOffSwitchStyle())
                .disabled(busy)
                .help(chat.watched ? "\(assistantName) is told when this chat finishes a reply. Click to turn off."
                                   : "Off. Click to let \(assistantName) know when this chat finishes a reply.")
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 6)
        .background(chat.watched ? Color.green.opacity(0.10) : Color.clear)
        .contentShape(Rectangle())
        .contextMenu {
            Button("Copy ID") { copyToClipboard(chat.chatID) }
        }
    }
}

/// Drawn by hand so On stays green even when the window is in the background (the system switch turns gray there).
struct OnOffSwitchStyle: ToggleStyle {
    @Environment(\.isEnabled) private var isEnabled

    func makeBody(configuration: Configuration) -> some View {
        Button {
            configuration.isOn.toggle()
        } label: {
            Capsule()
                .fill(configuration.isOn ? Color.green : Color.gray.opacity(0.35))
                .frame(width: 40, height: 22)
                .overlay(alignment: configuration.isOn ? .trailing : .leading) {
                    Circle().fill(Color.white).shadow(radius: 1, y: 0.5).padding(2)
                }
                .animation(.easeOut(duration: 0.12), value: configuration.isOn)
                .opacity(isEnabled ? 1 : 0.5)
                .contentShape(Capsule())
        }
        .buttonStyle(.plain)
        .accessibilityLabel("Watch this chat")
        .accessibilityValue(configuration.isOn ? "On" : "Off")
        .accessibilityAddTraits(.isToggle)
    }
}

func copyToClipboard(_ text: String) {
    NSPasteboard.general.clearContents()
    NSPasteboard.general.setString(text, forType: .string)
}

// MARK: - App

final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }
}

@main
struct TaskRelayApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate

    var body: some Scene {
        Window("Task Relay", id: "main") {
            ContentView()
        }
        .defaultSize(width: 640, height: 720)
        .commands {
            CommandGroup(replacing: .newItem) {}
        }
    }
}
