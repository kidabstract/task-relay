// Task Relay for OpenCode: when a top-level chat finishes a turn, hand its reply to `taskrelay hook opencode`.
// Read-only toward OpenCode: it only listens to events and reads session metadata. It never prompts or changes a chat.
import { spawn } from "node:child_process"
import { homedir } from "node:os"
import { join } from "node:path"

const BIN = join(homedir(), ".taskrelay", "bin", "taskrelay")

function run(args, input, env) {
  return new Promise((resolve) => {
    try {
      const child = spawn("/usr/bin/python3", [BIN, ...args], { env, stdio: ["pipe", "ignore", "ignore"] })
      child.on("error", () => resolve())
      child.on("close", () => resolve())
      child.stdin.on("error", () => {})
      child.stdin.end(JSON.stringify(input))
    } catch {
      resolve()
    }
  })
}

function items(page) {
  if (Array.isArray(page)) return page
  return page?.items ?? page?.data ?? page?.sessions ?? []
}

export default {
  id: "taskrelay",
  async setup(ctx) {
    const env = { ...process.env }
    if (ctx.options?.home) env.TASKRELAY_HOME = String(ctx.options.home)
    const here = ctx.location?.directory
    const info = new Map() // sessionID -> { parentID, title, directory }
    const turns = new Map() // sessionID -> { messageID, parts: [] }

    const describe = async (sessionID) => {
      if (info.has(sessionID)) return info.get(sessionID)
      let s
      try {
        s = await ctx.session.get({ sessionID })
      } catch {
        return undefined
      }
      const d = {
        parentID: s.parentID ?? null,
        title: s.title ?? "",
        directory: s.location?.directory ?? "",
        updated: s.time?.updated ?? s.time?.created ?? Date.now(),
      }
      info.set(sessionID, d)
      return d
    }

    const index = (list) =>
      run(["opencode-index"], list.map((s) => ({ id: s.id, title: s.title, directory: s.directory, updated: s.updated })), env)

    try {
      const page = await ctx.session.list({ limit: 100 })
      const top = items(page)
        .filter((s) => !s.parentID)
        .map((s) => ({
          id: s.id,
          title: s.title ?? "",
          directory: s.location?.directory ?? "",
          updated: s.time?.updated ?? s.time?.created ?? 0,
        }))
      if (top.length) await index(top)
    } catch {}

    const controller = new AbortController()
    void (async () => {
      try {
        const types = ["session.created", "session.renamed", "session.text.ended", "session.execution.succeeded"]
        for await (const event of ctx.event.subscribe({ types, signal: controller.signal })) {
          const data = event.data ?? {}
          const sessionID = data.sessionID
          if (!sessionID) continue
          if (event.type === "session.text.ended") {
            const cur = turns.get(sessionID)
            if (!cur || cur.messageID !== data.assistantMessageID)
              turns.set(sessionID, { messageID: data.assistantMessageID, parts: [data.text ?? ""] })
            else cur.parts.push(data.text ?? "")
            continue
          }
          const d = await describe(sessionID)
          if (!d || d.parentID) continue
          // OpenCode runs one copy of this plugin per open project; each handles only its own project's chats.
          if (here && d.directory && d.directory !== here) continue
          if (event.type === "session.renamed") d.title = data.title ?? d.title
          d.updated = event.created ?? Date.now()
          await index([{ id: sessionID, ...d }])
          if (event.type !== "session.execution.succeeded") continue
          const turn = turns.get(sessionID)
          turns.delete(sessionID)
          await run(
            ["hook", "opencode"],
            {
              session_id: sessionID,
              hook_event_name: "Stop",
              turn_id: turn?.messageID ?? event.id,
              cwd: d.directory,
              last_assistant_message: (turn?.parts ?? []).join("\n\n"),
            },
            env,
          )
        }
      } catch {}
    })()
    return () => controller.abort()
  },
}
