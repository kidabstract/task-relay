# Task Relay

Task Relay tells your assistant (for example a ChatGPT dot you can text) when a local coding chat you chose finishes a reply. It works with **Claude Code**, **Codex** and **OpenCode** on macOS.

- Opt-in per chat, matched by exact session or thread ID. New chats are off by default.
- Read-only toward the coding chats: it never sends anything to them or acts on what they say.
- A small macOS app shows your chats, sorted by most recent reply, with an on/off switch for each.

**New here?** Follow the step-by-step guide in [GETTING_STARTED.md](GETTING_STARTED.md).

## How it works
1. **Claude Code:** a `Stop` hook in `~/.claude/settings.json` runs `bin/taskrelay hook claude`.
2. **Codex:** a `Stop` hook in `~/.codex/hooks.json` runs `bin/taskrelay hook codex`. The hook prints `{}` and never blocks or continues the chat.
3. **OpenCode:** a plugin (`integrations/opencode/taskrelay`) listens to OpenCode's event stream. When a top-level chat finishes a turn (`session.execution.succeeded`), it passes the reply text to `bin/taskrelay hook opencode`.
4. If the chat is watched, a notice is written to `~/.taskrelay/queue/` and, when texting is on, to `~/.taskrelay/outbox/`. Repeated events for the same reply are ignored. Turning a chat off deletes its unsent notices.
5. A launchd agent (`com.taskrelay.deliver`) sends outbox notices through the Messages app to your assistant's texting number, in creation order. Long notices are split into numbered parts.

Detail levels (`detail` in `~/.taskrelay/config.json`):
- `full`: the whole reply, exactly as written. It can include code, logs, private data and secrets.
- `summary`: three short lines, with paths, links, emails, phone numbers, addresses and secrets removed.
- `status`: labels only.

## Requirements
- macOS 14 or later, with `/usr/bin/python3` (standard library only).
- Xcode's `swiftc`, to build the app.
- For texting: Messages signed in to iMessage, and an assistant that accepts texts.

## Install
Clone into `~/.taskrelay`, then run only the steps you want:
```
git clone https://github.com/kidabstract/task-relay ~/.taskrelay
~/.taskrelay/bin/taskrelay-setup install-claude      # adds one Stop hook (backs up the file first)
~/.taskrelay/bin/taskrelay-setup install-codex       # then trust it in Codex: Settings > Hooks
~/.taskrelay/bin/taskrelay-setup install-opencode    # links the plugin into ~/.config/opencode/plugins/
~/.taskrelay/bin/taskrelay-setup imessage <assistant's texting number>
~/.taskrelay/bin/taskrelay-setup install-sender
~/.taskrelay/ui/build.sh                            # builds ~/Applications/Task Relay.app
```
Optionally set your assistant's name in `~/.taskrelay/config.json`: `"assistant_name": "Ada"`.

## Use
Open **Task Relay** and turn chats on or off, or use the command line:
```
~/.taskrelay/bin/taskrelay recent          # chats and IDs, most recent reply first
~/.taskrelay/bin/taskrelay on <chat-id>
~/.taskrelay/bin/taskrelay off <chat-id>   # or: off all
~/.taskrelay/bin/taskrelay list
~/.taskrelay/bin/taskrelay status
```

## Uninstall
```
~/.taskrelay/bin/taskrelay-setup uninstall               # hooks, plugin link and sender
~/.taskrelay/bin/taskrelay-setup uninstall --delete-data # also deletes ~/.taskrelay
```
Then drag **Task Relay** from `~/Applications` to the Trash.

## What can be verified
Task Relay can confirm that a reply finished, that exactly one notice was created, and that Messages accepted the text. It can't confirm iMessage delivery, or that your assistant read or answered the notice.

## Privacy
Nothing leaves your Mac except the texts to your assistant. Private data stays in `~/.taskrelay` and is excluded by `.gitignore`: `config.json`, `watches.json`, `queue/`, `outbox/`, `acks/`, `log/`, `state/` and `backups/`.
- For Claude Code chats that aren't open, Task Relay reads only the name line from the saved conversation file.
- For Codex, it reads only the chat-name index and file times.

## Tests
```
/usr/bin/python3 ~/.taskrelay/tests/test_taskrelay.py
```
They use a throwaway folder and fake chat lists, and never touch real chats.

## License
MIT. See [LICENSE](LICENSE).
