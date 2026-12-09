# Getting started with Task Relay

Task Relay tells your AI assistant (for example a ChatGPT dot with texting turned on) when a coding chat you choose finishes a reply. It works with Claude Code, Codex and OpenCode on a Mac. Nothing is watched until you switch a chat on.

## What you need
- A Mac with macOS 14 or later.
- Xcode (free from the App Store), to build the app.
- At least one of Claude Code, Codex or OpenCode.
- Optional, for texts: the Messages app signed in to iMessage, and an assistant that can receive texts.

## 1. Download it
1. Press Command-Space, type **Terminal**, and press Return.
2. Paste this line and press Return:
   ```
   git clone https://github.com/kidabstract/task-relay ~/.taskrelay
   ```

## 2. Connect your coding apps
In Terminal, paste the line for each app you use and press Return after each one.

- **Claude Code:**
  ```
  ~/.taskrelay/bin/taskrelay-setup install-claude
  ```
- **Codex:**
  ```
  ~/.taskrelay/bin/taskrelay-setup install-codex
  ```
  Then trust the hook once:
  1. Open the ChatGPT or Codex app.
  2. Press Command-, (Command and comma) to open Settings.
  3. Click **Hooks** in the list on the left.
  4. Find the hook described as "Task Relay: notify your assistant when a watched chat finishes a reply".
  5. Click **Review** or **Trust** and confirm.

  If there's no **Hooks** item, open any Codex chat and look for a **Review hooks** button above the message box.
- **OpenCode:**
  ```
  ~/.taskrelay/bin/taskrelay-setup install-opencode
  ```

## 3. Send notices to your assistant by text (optional)
1. Find your assistant's texting number. For a ChatGPT dot:
   1. Open the dot's profile.
   2. Click **Texting**.
   3. Verify your phone number.
   4. Save the contact card the dot sends you. Its number is the texting number.
2. In Terminal, paste this line with that number in place of the example, and press Return:
   ```
   ~/.taskrelay/bin/taskrelay-setup imessage +15555550123
   ```
3. Paste this line and press Return:
   ```
   ~/.taskrelay/bin/taskrelay-setup install-sender
   ```
4. The first time a notice is sent, macOS asks to allow control of Messages. Click **OK**.

Without this step, notices are only saved on your Mac in `~/.taskrelay/queue`.

## 4. Build the app
1. In Terminal, paste this line and press Return:
   ```
   ~/.taskrelay/ui/build.sh
   ```
   When it finishes, you should see `Built .../Applications/Task Relay.app`.
2. Click the Finder icon in the Dock.
3. In the menu bar at the top, click **Go**, then **Home**.
4. Open the **Applications** folder.
5. Double-click **Task Relay**.

If macOS says the app can't be opened:
1. Close the warning.
2. Hold the Control key and click **Task Relay**.
3. Choose **Open**, then click **Open** again.

## 5. Use it
- Click a chat's switch so it turns green. Each time that chat finishes a reply, a notice goes to your assistant.
- Click the switch again to stop. Turning a chat off deletes any of its notices that haven't been sent.
- Chats are sorted by most recent reply. Use the search box to find one by name, folder or ID.

## What is sent
By default, each notice is a short summary. File paths, links, emails, phone numbers, addresses and passwords are removed.

To change this, edit `~/.taskrelay/config.json`:
- `"detail": "full"` sends each whole reply, exactly as written, including any code or private details in it.
- `"detail": "status"` sends labels only.
- `"assistant_name": "Ada"` shows your assistant's name in the app.

For example:
```json
{
  "detail": "summary",
  "assistant_name": "Ada"
}
```

## What Task Relay can and can't confirm
It can confirm that a chat finished a reply, that exactly one notice was made, and that Messages accepted the text. It can't confirm that the text was delivered, or that your assistant read or answered it.

## Uninstall
1. In Terminal, paste this line and press Return:
   ```
   ~/.taskrelay/bin/taskrelay-setup uninstall --delete-data
   ```
   This removes the hooks, the OpenCode plugin link, the sender and the `~/.taskrelay` folder.
2. Drag **Task Relay** from the Applications folder in your home folder to the Trash.
