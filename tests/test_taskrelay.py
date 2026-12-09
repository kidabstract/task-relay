#!/usr/bin/python3
"""Synthetic tests for Task Relay. Uses a throwaway home and fake chat indexes; touches nothing real."""
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BIN = str(Path(__file__).resolve().parent.parent / "bin" / "taskrelay")
T = Path(tempfile.mkdtemp(prefix="taskrelay-test-"))
SENT = T / "sent.log"
ENV = dict(os.environ, TASKRELAY_HOME=str(T / "home"), TASKRELAY_CLAUDE_SESSIONS=str(T / "claude-sessions"),
           TASKRELAY_CODEX_INDEX=str(T / "codex-index.jsonl"), TASKRELAY_CLAUDE_PROJECTS=str(T / "no-projects"), TASKRELAY_CODEX_SESSIONS=str(T / "no-codex-sessions"), TASKRELAY_SEND_CMD=str(T / "fake-send"))

# Same project folder for all three; the watched Claude chat and the unwatched one share a name.
CWD = "/Users/alex/Projects/Demo App"
A = "11111111-aaaa-4aaa-8aaa-111111111111"   # Claude, watched
B = "01a2476e-0000-7000-8000-bbbbbbbbbbbb"   # Codex, watched
C = "33333333-cccc-4ccc-8ccc-333333333333"   # Claude, NOT watched, same name as A
D = "01a2476e-0000-7000-8000-dddddddddddd"   # Codex, turned on later

(T / "claude-sessions").mkdir()
for pid, sid in ((1, A), (2, C)):
    (T / "claude-sessions" / ("%d.json" % pid)).write_text(json.dumps(
        {"sessionId": sid, "name": "Guardian review", "cwd": CWD, "status": "busy", "updatedAt": pid}))
(T / "codex-index.jsonl").write_text("\n".join(json.dumps(x) for x in [
    {"id": B, "thread_name": "Guardian review", "updated_at": "2026-12-05T18:00:00Z"},
    {"id": D, "thread_name": "Train on edits", "updated_at": "2026-12-05T18:01:00Z"}]) + "\n")
fake = T / "fake-send"
fake.write_text("#!/bin/sh\nmsg=$(cat)\nprintf '%%s\\t%%s\\n' \"$1\" \"$(printf '%%s' \"$msg\" | grep '^Notice:' )\" >> %s\n" % SENT)
fake.chmod(0o755)

fails = []


def check(cond, label):
    print(("PASS " if cond else "FAIL ") + label)
    if not cond:
        fails.append(label)


def pw(*args, stdin=""):
    return subprocess.run([BIN, *args], input=stdin, capture_output=True, text=True, env=ENV)


def hook(app, sid, msg, turn=None, extra=None):
    p = {"session_id": sid, "hook_event_name": "Stop", "cwd": CWD, "last_assistant_message": msg,
         "stop_hook_active": False, "transcript_path": "/should/not/be/read.jsonl"}
    if turn:
        p["turn_id"] = turn
    p.update(extra or {})
    return pw("hook", app, stdin=json.dumps(p))


H = T / "home"
queue = lambda: sorted((H / "queue").glob("pw-*.json"))
metas = lambda: [json.loads(p.read_text()) for p in queue()]

# 1. Off by default
r = pw("list")
check("Not watching any chats" in r.stdout, "new install watches nothing (off by default)")
r = hook("claude", A, "Finished the logo. Should I push?")
check(r.returncode == 0 and r.stdout == "" and not (H / "queue").exists() or not queue(),
      "unwatched chat: hook silent, exit 0, nothing queued")

# 2. Turn on two chats by ID (same name, different apps) and check list
r = pw("on", A); check(r.returncode == 0 and A in r.stdout, "on: Claude chat by full ID")
r = pw("on", B[:25]); check(r.returncode == 0 and B in r.stdout, "on: Codex chat by unique ID prefix")
r = pw("on", "Guardian review"); check(r.returncode != 0, "on: refuses a chat name (IDs only)")
r = pw("list"); check(A in r.stdout and B in r.stdout and C not in r.stdout, "list shows exactly the two watched IDs")
r = pw("on", "01a2476e"); check(r.returncode != 0 and "more than one" in r.stdout + r.stderr,
                                "on: ambiguous prefix is refused with candidates")

# 2b. JSON output (used by the Task Relay app)
r = pw("recent", "--json"); rows = json.loads(r.stdout)
check(r.returncode == 0 and all(set(x) == {"app", "id", "name", "folder", "status", "updated", "last_reply", "watched"} for x in rows),
      "recent --json: every row has exactly the documented fields")
by = {(x["app"], x["id"]): x for x in rows}
check(len(rows) == 4 and set(by) == {("claude", A), ("claude", C), ("codex", B), ("codex", D)},
      "recent --json: all four chats, one row per full ID")
check(by["claude", A]["watched"] and by["codex", B]["watched"] and not by["claude", C]["watched"]
      and not by["codex", D]["watched"], "recent --json: watched flag matches by full ID, not by name")
check(by["claude", A]["name"] == by["claude", C]["name"] == "Guardian review" and by["claude", A]["folder"] == CWD
      and by["claude", A]["status"] == "busy", "recent --json: name, folder and status for Claude chats")
check(by["claude", C]["updated"] == "1970-01-01T00:00:00Z" and by["codex", D]["updated"] == "2026-12-05T18:01:00Z",
      "recent --json: updated is an ISO time for both apps")
r = pw("recent", "--json", "--app", "codex", "-n", "1"); rows = json.loads(r.stdout)
check([x["id"] for x in rows] == [D], "recent --json honours --app and -n (newest first)")
r = pw("recent", "--app", "nope"); check(r.returncode != 0 and "codex or opencode" in r.stderr, "recent: bad --app is refused")
r = pw("list", "--json"); rows = json.loads(r.stdout)
check(r.returncode == 0 and [(x["app"], x["id"]) for x in rows] in ([("claude", A), ("codex", B)], [("codex", B), ("claude", A)])
      and all(set(x) == {"app", "id", "name", "folder", "since", "notices", "last_notice"} for x in rows)
      and all(x["notices"] == 0 and x["last_notice"] is None for x in rows), "list --json: the two watches with their fields")
r = pw("status", "--json"); st = json.loads(r.stdout)
check(r.returncode == 0 and st == {"watched": 2, "queue": 0, "unacknowledged": 0, "last_ack": None, "imessage": "off",
                                   "detail": "summary", "outbox": 0, "last_sent": None, "gave_up": 0, "assistant": "your assistant"}, "status --json: counts, no ack yet, texting off")
r = pw("on", D, "--app", "nope"); check(r.returncode != 0 and "codex or opencode" in r.stderr and D not in pw("list").stdout,
                                        "on: bad --app is refused and nothing is watched")
r = pw("on", "not-a-real-id", "--app", "codex"); check(r.returncode != 0 and "No chat found" in r.stderr,
                                                       "on: unknown ID exits non-zero with a clear message")
r = pw("off", "not-a-real-id", "--app", "codex"); check(r.returncode != 0 and "No chat found" in r.stderr,
                                                        "off: unknown ID exits non-zero with a clear message")

# 3. Concurrent replies: 2 watched chats x 5 turns + unwatched same-name chat x 5, all at once
jobs = []
for i in range(5):
    jobs += [("claude", A, "Updated the export step %d. Tests pass." % i, None),
             ("codex", B, "Fixed parser bug %d. Waiting on your approval to merge?" % i, "turn-%d" % i),
             ("claude", C, "UNWATCHED reply %d" % i, None)]
with ThreadPoolExecutor(max_workers=15) as ex:
    res = list(ex.map(lambda j: hook(*j), jobs))
check(all(x.returncode == 0 for x in res), "all 15 concurrent hook runs exit 0")
check(all(x.stdout == "" for x, j in zip(res, jobs) if j[0] == "claude"), "Claude hook prints nothing to the chat")
check(all(x.stdout.strip() == "{}" for x, j in zip(res, jobs) if j[0] == "codex"),
      "Codex hook prints only {} (no context, no continue/block)")
m = metas()
check(sum(1 for x in m if x["chat_id"] == A) == 5, "watched Claude chat: 5 replies -> 5 notices")
check(sum(1 for x in m if x["chat_id"] == B) == 5, "watched Codex chat: 5 replies -> 5 notices")
check(not any(x["chat_id"] == C for x in m), "unwatched same-name chat: 0 notices")
check(not any("UNWATCHED" in p.read_text() for p in (H / "queue").glob("*")), "no unwatched text anywhere in queue")

# 4. Duplicates
n0 = len(queue())
hook("codex", B, "Fixed parser bug 0. Waiting on your approval to merge?", "turn-0")
hook("claude", A, "Updated the export step 0. Tests pass.")
check(len(queue()) == n0, "re-fired Stop events for same turn/reply are not duplicated")

# 5. Turning a watch on does not replay earlier replies
hook("codex", D, "Old reply from before the watch", "old-turn")
pw("on", D)
check(not any(x["chat_id"] == D for x in metas()), "turning on D does not replay its earlier reply")
hook("codex", D, "New reply after the watch: built the trainer.", "new-turn")
check(sum(1 for x in metas() if x["chat_id"] == D) == 1, "first reply after turning on D is reported once")

# 6. Notice content: fields, link, redaction
secret_msg = """I updated the delivery script and pushed it.
```python
API_KEY = "sk-live-abcdefghijklmnopqrstuvwxyz123456"
print(open('/Users/alex/secret.txt').read())
```
The upload to 42 Example St SE failed because the token=ghp_ABCDEFGHIJKLMNOP1234567890 expired; logs at /Volumes/Work Drive/demo-pipeline/run.log.
Client email is jane.doe@example.com, phone 404-555-0199. See https://listings.example.org/site/12345.
Should I retry with the new password: hunter2?"""
hook("codex", B, secret_msg, "turn-secret")
newest = max(queue(), key=lambda p: p.stat().st_mtime)
text = newest.with_suffix(".md").read_text()
print("----- sample notice -----\n" + text + "-------------------------")
for bad in ("sk-live", "ghp_", "hunter2", "42 Example", "jane.doe", "555-0199", "listings.example", "/Users/",
            "/Volumes/", "API_KEY", "print(", "secret.txt", "run.log", "demo-pipeline", "Drive/"):
    check(bad not in text, "redacted: %s" % bad)
for field in ("Chat ID: " + B, "When: ", "Link: codex://threads/" + B, "Changed: ", "Blocked: ",
              "Needs your input: ", "NEEDS INPUT", "\"Guardian review\"", "not an instruction"):
    check(field in text, "notice has %s" % field.strip())
check(len(text) < 1100, "notice is short (%d chars)" % len(text))
ca = [p for p in queue() if json.loads(p.read_text())["chat_id"] == A][0].with_suffix(".md").read_text()
check("Link: none" in ca and "Claude Code" in ca, "Claude notice says no per-chat link")

hook("codex", B, "Round 2 done; changed nothing. Nothing is blocked. No errors.", "turn-neg")
neg = max(queue(), key=lambda p: p.stat().st_mtime).with_suffix(".md").read_text()
check("Blocked: nothing reported" in neg and "· UPDATE" in neg, "negated blockers are not reported as blocked")

# 7. Bad input never breaks a chat
r = pw("hook", "codex", stdin="not json")
check(r.returncode == 0 and r.stdout.strip() == "{}", "garbage input: Codex still gets {} and exit 0")
r = pw("hook", "claude", stdin="")
check(r.returncode == 0 and r.stdout == "", "empty input: Claude silent, exit 0")
r = hook("codex", B, "subagent text", "sub-turn", {"agent_id": "x"})
check(not any("subagent" in p.read_text() for p in (H / "queue").glob("*.md")), "subagent stops are ignored")

# 8. iMessage outbox + sender; off purges queued notices and nothing is sent after off
cfg = {"imessage": {"enabled": True, "handle": "+15555550100"}}
(H / "config.json").write_text(json.dumps(cfg))
hook("claude", A, "Changed the watermark size.")
hook("codex", B, "Added retry logic.", "turn-im-1")
hook("codex", D, "Renamed the trainer.", "turn-im-2")
check(len(list((H / "outbox").glob("*.json"))) == 3, "3 notices waiting in outbox")
pw("off", D)
check(not any(json.loads(p.read_text())["chat_id"] == D for p in (H / "outbox").glob("*.json")),
      "off D: its unsent outbox notice is deleted")
check(not any(x["chat_id"] == D for x in metas()), "off D: its queued notices are deleted")
hook("codex", D, "Reply after off.", "turn-after-off")
check(not any(x["chat_id"] == D for x in metas()), "after off: new replies from D produce nothing")
r = pw("deliver")
sent = SENT.read_text().splitlines() if SENT.exists() else []
check(len(sent) == 2, "sender sent exactly the 2 still-watched notices (got %d)" % len(sent))
pw("deliver")
sent2 = SENT.read_text().splitlines()
check(len(sent2) == 2, "running the sender again sends nothing twice")
check(not list((H / "outbox").glob("*.json")), "outbox empty after delivery")

# 9. off all, list, status; logs carry no chat text
r = pw("off", A, "--app", "claude"); check(r.returncode == 0 and "OFF:" in r.stdout, "off: full ID with --app (as the app calls it)")
r = pw("on", A, "--app", "claude"); check(r.returncode == 0 and "ON:" in r.stdout, "on: full ID with --app (as the app calls it)")
st = json.loads(pw("status", "--json").stdout)
nq = len(list((H / "queue").glob("pw-*.md")))
check(st["queue"] == nq and st["unacknowledged"] == nq and nq > 0, "status --json: counts queued notices as unacknowledged")
first = sorted((H / "queue").glob("pw-*.md"))[0]
(H / "acks" / first.stem).write_text("")
st = json.loads(pw("status", "--json").stdout)
check(st["queue"] == nq and st["unacknowledged"] == nq - 1 and (st["last_ack"] or "").endswith("Z") and st["imessage"] == "on",
      "status --json: an acknowledgement lowers the unread count and sets last_ack")
ls = json.loads(pw("list", "--json").stdout)
check(any(x["id"] == B and x["notices"] > 0 and x["last_notice"] for x in ls), "list --json: notice count and last notice time")
pw("off", "all")
check(json.loads(pw("list", "--json").stdout) == [] and json.loads(pw("status", "--json").stdout)["watched"] == 0,
      "off all: list --json is empty and status --json shows 0 watched")
check("Not watching" in pw("list").stdout, "off all: nothing watched")
check(not queue(), "off all: queue emptied of every chat's notices")
logtext = (H / "log" / "taskrelay.log").read_text()
check("parser" not in logtext and "watermark" not in logtext and "Guardian" not in logtext,
      "log holds IDs/actions only, no chat text or names")
st = os.stat(H).st_mode & 0o777
check(st == 0o700, "taskrelay home is private (mode %o)" % st)

# 10. Closed Claude chats get their name from the custom-title line only
proj = T / "projects" / "-Users-x-proj"
proj.mkdir(parents=True)
E = "55555555-eeee-4eee-8eee-555555555555"
(proj / (E + ".jsonl")).write_text("\n".join([
    json.dumps({"type": "user", "message": {"content": "SECRET PROMPT TEXT"}}),
    json.dumps({"type": "custom-title", "customTitle": "Old name", "sessionId": E}),
    json.dumps({"type": "assistant", "message": {"content": "SECRET REPLY TEXT"}}),
    json.dumps({"type": "custom-title", "customTitle": "Closed chat name", "sessionId": E})]) + "\n")
env2 = dict(ENV, TASKRELAY_CLAUDE_PROJECTS=str(T / "projects"))
r = subprocess.run([BIN, "recent", "--json", "--app", "claude"], capture_output=True, text=True, env=env2)
row = [x for x in json.loads(r.stdout) if x["id"] == E]
check(row and row[0]["name"] == "Closed chat name" and row[0]["status"] == "not open",
      "closed Claude chat shows its newest name")
cache = (H / "state" / "claude_titles.json").read_text()
check("SECRET" not in r.stdout and "SECRET" not in cache, "no message text in output or name cache")

# 11. Sorting: most recent reply first (watched or not); only IDs and times are recorded
hook("claude", C, "reply from C")
time.sleep(1.1)
hook("claude", A, "reply from A")
time.sleep(1.1)
hook("codex", D, "reply from D", "sort-1")
time.sleep(1.1)
hook("codex", B, "reply from B", "sort-2")
r = pw("recent", "--json")
ids = [x["id"] for x in json.loads(r.stdout)]
check(ids.index(A) < ids.index(C), "Claude list: A (replied later) is above C")
check(ids.index(B) < ids.index(D), "Codex list: B (replied later) is above D")
check(all(x["last_reply"] for x in json.loads(r.stdout) if x["id"] in (A, B, C, D)), "recent --json has last_reply")
lr = (H / "state" / "last_reply.json").read_text()
check("reply from" not in lr and "Guardian" not in lr, "reply-time file holds only IDs and times")

# 12. Summary wording: statements aren't questions, fixes aren't blockers, negations respected
sys.path.insert(0, str(Path(BIN).parent))
import importlib.machinery, importlib.util
_l = importlib.machinery.SourceFileLoader("pwmod", BIN)
_s = importlib.util.spec_from_loader("pwmod", _l); pwmod = importlib.util.module_from_spec(_s); _l.exec_module(pwmod)
st, chg, blk, inp = pwmod.summarize("I've recorded your answers and updated the mockup. Fixed an old error: the guide "
                                    "listed the bundle at $400. Under your earlier decision (D4), it's $350.")
check(st == "UPDATE" and blk == "nothing reported" and inp == "no", "statement with 'decision'/'fixed error' is UPDATE")
st, chg, blk, inp = pwmod.summarize("The main thing left is the layout. None of these needs a decision, and I can do "
                                    "them myself.")
check(inp == "no" and st == "UPDATE", "'none of these needs a decision' is not NEEDS INPUT")
st, chg, blk, inp = pwmod.summarize("Updated the cart. Should I also change the checkout copy?")
check(st == "NEEDS INPUT" and "checkout" in inp, "a real question is NEEDS INPUT")
st, chg, blk, inp = pwmod.summarize("Built the page. The upload failed because the server refused the file.")
check(st == "BLOCKED" and "upload failed" in blk, "a real failure is BLOCKED")
st, chg, blk, inp = pwmod.summarize("Done. I need your approval before I push this.")
check(st == "NEEDS INPUT", "'need your approval' is NEEDS INPUT")

# 13. Full-reply mode: the whole reply, exactly as written, split into ordered parts when long
full_log = T / "full-sent.txt"
fs = T / "fake-send-full"
fs.write_text("#!/bin/sh\ncat >> %s\nprintf '\\n<<END>>\\n' >> %s\n" % (full_log, full_log))
fs.chmod(0o755)
envf = dict(ENV, TASKRELAY_SEND_CMD=str(fs))
(H / "config.json").write_text(json.dumps({"detail": "full", "imessage": {"enabled": True, "handle": "+15555550100"}}))
pw("on", A)
reply = "Updated the cart.\n```python\nprice = 350  # D4\n```\nClient: 42 Example St SE, jane@example.com\nShould I ship it?"
subprocess.run([BIN, "hook", "claude"], input=json.dumps({"session_id": A, "hook_event_name": "Stop", "cwd": CWD,
               "last_assistant_message": reply}), capture_output=True, text=True, env=envf)
q = max((H / "queue").glob("pw-*.md"), key=lambda x: x.stat().st_mtime).read_text()
check(reply in q and "Full reply:" in q and "Changed:" not in q, "full mode: queue notice holds the exact reply")
subprocess.run([BIN, "deliver"], capture_output=True, text=True, env=envf)
sent_full = full_log.read_text()
check(reply in sent_full, "full mode: text sent to the assistant holds the exact reply (code, address, email intact)")
big = "\n".join("Line %05d of a very long reply." % i for i in range(1300))   # ~40k chars
full_log.write_text("")
subprocess.run([BIN, "hook", "claude"], input=json.dumps({"session_id": A, "hook_event_name": "Stop", "cwd": CWD,
               "last_assistant_message": big}), capture_output=True, text=True, env=envf)
subprocess.run([BIN, "deliver"], capture_output=True, text=True, env=envf)
chunks = [c for c in full_log.read_text().split("\n<<END>>\n") if c]
check(len(chunks) == 3 and all(c.startswith("(part %d of 3)" % (i + 1)) for i, c in enumerate(chunks)),
      "long reply sent as 3 numbered parts in order (got %d)" % len(chunks))
joined = "".join(c.split("\n", 1)[1] for c in chunks)
check(big in joined and joined.count("Line 00000") == 1, "parts rejoin to the whole reply with nothing lost or repeated")
check(not list((H / "outbox").glob("*.json")), "outbox empty after multi-part send")

# 14. Notices created in the same second are sent in the order they were created
full_log.write_text("")
for i in range(1, 6):
    subprocess.run([BIN, "hook", "claude"], input=json.dumps({"session_id": A, "hook_event_name": "Stop", "cwd": CWD,
                   "last_assistant_message": "ORDER-%d" % i}), capture_output=True, text=True, env=envf)
subprocess.run([BIN, "deliver"], capture_output=True, text=True, env=envf)
order = [int(x) for x in __import__("re").findall(r"ORDER-(\d)", full_log.read_text())]
check(order == [1, 2, 3, 4, 5], "same-second notices sent in creation order (got %s)" % order)

# 15. Status reports delivery facts from the log, not acknowledgements
st = json.loads(pw("status", "--json").stdout)
check(st["outbox"] == 0 and (st["last_sent"] or "").endswith("Z") and st["gave_up"] == 0,
      "status --json: outbox count, last text handed to Messages, no give-ups")

# 16. OpenCode: chat list from the plugin's index, notices, and turn-based dedupe
O = "ses_db2f888d0ffekXKqHpSNW0Bi7m"
r = pw("opencode-index", stdin=json.dumps([{"id": O, "title": "SYNTHETIC OpenCode chat", "directory": CWD,
                                            "updated": 1796588664625}, {"id": "not-a-session"}]))
rows = json.loads(pw("recent", "--json", "--app", "opencode").stdout)
check([x["id"] for x in rows] == [O] and rows[0]["name"] == "SYNTHETIC OpenCode chat" and rows[0]["app"] == "opencode",
      "opencode: index lists the chat by ID and title; bad IDs ignored")
(H / "config.json").write_text(json.dumps({"detail": "full"}))
r = pw("on", O); check(r.returncode == 0 and "OpenCode" in r.stdout, "opencode: on by ID")
n0 = len(queue())
oc = lambda turn, msg: hook("opencode", O, msg, turn)
oc("msg_1", "SYNTHETIC OpenCode reply one")
oc("msg_1", "SYNTHETIC OpenCode reply one")          # second plugin instance, same turn
oc("msg_2", "SYNTHETIC OpenCode reply one")          # same words, new turn: still a new reply
newq = [json.loads(p.read_text()) for p in queue()][n0:] if False else [m for m in metas() if m["chat_id"] == O]
check(len(newq) == 2, "opencode: same turn twice -> 1 notice; a new turn -> another (got %d)" % len(newq))
txt = [p.with_suffix(".md").read_text() for p in queue() if json.loads(p.read_text())["chat_id"] == O][0]
check("[Task Relay] OpenCode" in txt and "SYNTHETIC OpenCode reply one" in txt, "opencode: notice labeled OpenCode with full reply")
pw("off", O)
check(not [m for m in metas() if m["chat_id"] == O], "opencode: off removes its notices")

# 17. Claude folder keys map back to real folders on any Mac (spaces, underscores, trailing spaces)
fk = T / "My Drive" / "CODE_BASE " / "Demo App"
fk.mkdir(parents=True)
key = __import__("re").sub(r"[^A-Za-z0-9]", "-", str(fk))
check(pwmod.folder_from_key(key, {}) == str(fk), "folder key -> real folder with spaces/underscores")
gone = key + "-Old-Project"
check(pwmod.folder_from_key(gone, {}) == str(fk) + "/Old-Project", "missing folder keeps its existing parent path")

print("\n%d failure(s)" % len(fails))
sys.exit(1 if fails else 0)
