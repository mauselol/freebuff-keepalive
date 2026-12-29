"""Resume the selected Freebuff chat in a real Windows console. Ctrl+Break quits."""
import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import win32console as con
import win32file

CONFIG = Path(os.environ.get("FREEBUFF_CONFIG_DIR") or Path.home() / ".config/manicode").expanduser().resolve()
EMPTY = "Enter a coding task or / for commands"
BLOCKED = re.compile(
    r"esc to (?:stop|cancel|interrupt)|ctrl\+c to (?:stop|cancel|interrupt)|"
    r"waiting for approval|allow once|always allow|trust this|take over|"
    r"confirm payment|buy credits|upgrade to continue|rate limit|quota exceeded|"
    r"nothing to continue|sign in to continue|press enter to confirm", re.I)
ENDED = re.compile(r"(?:free )?session (?:has ended|ended|is used|expired|is over)|"
    r"freebuff (?:has )?stopped", re.I)


def screen():
    # Freebuff can switch to an alternate screen after startup.
    h = win32file.CreateFile("CONOUT$", win32file.GENERIC_READ, 3, None, 3, 0, None)
    out = con.PyConsoleScreenBufferType(h.Detach())
    try:
        info = out.GetConsoleScreenBufferInfo()
        window, width = info["Window"], info["Size"].X
        top = max(window.Top, window.Bottom - 39)
        text = out.ReadConsoleOutputCharacter(
            width * (window.Bottom - top + 1), con.PyCOORDType(0, top))
        return "\n".join(text[i:i+width].rstrip() for i in range(0, len(text), width))
    finally:
        out.Close()


def send(text):
    events = []
    for ch in text:
        for down in (True, False):
            event = con.PyINPUT_RECORDType(con.KEY_EVENT)
            event.KeyDown = down
            event.Char = ch
            event.VirtualKeyCode = ord(ch.upper())
            event.RepeatCount = 1
            events.append(event)
    if con.GetStdHandle(con.STD_INPUT_HANDLE).WriteConsoleInput(events) != len(events):
        raise RuntimeError("Incomplete console input")


def prompt_blocker(view, typed=False):
    bottom = "\n".join(view.splitlines()[-12:])
    if BLOCKED.search(bottom):
        return "Busy or confirmation required"
    if "Chat:" not in bottom:
        return "Chat footer not visible"
    # Match the last nonempty boxed row, not a quoted prompt in scrollback.
    for row in reversed(bottom.splitlines()):
        row = row.strip()
        if not (row.startswith("│") and row.endswith("│")):
            continue
        field = row[1:-1].strip()
        if not field:
            continue
        cursor = r"[▍▎▏█]?"
        pattern = "continue" + cursor if typed else cursor + re.escape(EMPTY)
        if re.fullmatch(pattern, field):
            return None
        break
    return "Draft not recognized" if typed else "Empty prompt not recognized"


def ready(view, typed=False):
    return prompt_blocker(view, typed) is None


def watch(proc, messages, submit=True, diagnose=False):
    previous = None

    def status(reason):
        nonlocal previous
        if diagnose and reason != previous:
            con.SetConsoleTitle("Diagnostic: " + reason)
            previous = reason

    stamp = last_sent = pending = None
    ended_sent = False
    turn = None
    stable = time.monotonic()
    retry_enter = 0
    while proc.poll() is None:
        time.sleep(.25)
        view = screen()
        now = time.monotonic()
        if retry_enter and now >= retry_enter:
            retry_enter = 0
            if ready(view, True) and proc.poll() is None:
                send("\r")
        blocker = prompt_blocker(view)
        if blocker:
            status(blocker)
            stable = now
            continue
        try:
            modified = messages.stat().st_mtime_ns
            if modified != stamp:
                last = json.loads(messages.read_bytes())[-1]
                turn = (last.get("id"), last.get("isComplete"), last.get("variant"))
                stamp = modified
        except (OSError, ValueError, IndexError):
            status("Cannot read saved chat")
            stable = now
            continue
        # A redraw or an animated ad isn't a new assistant turn.
        ended = bool(ENDED.search(view.split(EMPTY)[0][-600:]))
        if not ended and (turn[2] != "ai" or not turn[1]):
            status("Last saved turn is not a completed assistant reply")
            stable = now
            continue
        if last_sent == turn and (not ended or ended_sent):
            continue
        key = (turn, ended)
        if key != pending:
            pending, stable = key, now
        if now - stable < 5:
            status("Checking for five seconds of idle time")
            continue
        if diagnose:
            status("Ready; no input sent")
            continue
        if proc.poll() is not None or not ready(screen()):
            continue
        send("continue")
        last_sent, ended_sent = turn, ended
        time.sleep(.45)
        if proc.poll() is not None or not ready(screen(), True):
            continue
        if not submit:
            return
        send("\r")
        retry_enter = now + 3
        stable = now
        con.SetConsoleTitle("Freebuff | sent continue | Ctrl+Break to stop")
    if diagnose:
        print("Last diagnostic:", previous)


def projects():
    recent = CONFIG / "recent-projects.json"
    if not recent.exists():
        return []
    data = json.loads(recent.read_bytes())
    return list(dict.fromkeys(Path(entry["path"]) for entry in data
                              if isinstance(entry, dict) and isinstance(entry.get("path"), str)
                              and Path(entry["path"]).is_absolute() and Path(entry["path"]).is_dir()))


def chats(cwd):
    root = CONFIG / "projects" / cwd.name / "chats"
    files = [p for p in root.glob("*/chat-messages.json") if p.is_file() and p.stat().st_size > 2]
    return sorted(files, key=lambda p: p.stat().st_mtime_ns, reverse=True)


def choose(label, items, allow_path=False):
    print(f"\n{label}")
    for i, item in enumerate(items, 1):
        print(f"  {i}. {item}")
    while True:
        value = input("Number or full folder path: " if allow_path else "Chat number: ").strip().strip('"')
        if value.isdecimal() and 1 <= int(value) <= len(items):
            return int(value) - 1
        if allow_path and Path(value).is_absolute() and Path(value).is_dir():
            return Path(value)
        print("Invalid selection. Ctrl+C cancels.")


def select_chat():
    paths = projects()
    choice = choose("Select a Freebuff workspace", paths, True)
    cwd = choice if isinstance(choice, Path) else paths[choice]
    return cwd, select_conversation(cwd)


def select_conversation(cwd):
    files = chats(cwd)
    if not files:
        raise ValueError(f"No saved chats for {cwd}. Start a Freebuff chat there first.")
    labels = []
    for file in files:
        title = file.with_name("chat-title.txt")
        name = title.read_text(encoding="utf-8", errors="replace") if title.exists() else ""
        name = "".join(c for c in name if c.isprintable())[:90]
        labels.append(f"{file.parent.name}  {name}")
    return files[choose(f"{cwd} - select a chat to auto-continue", labels)].parent.name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cwd", type=Path)
    parser.add_argument("--pick", action="store_true", help="Choose a local workspace and chat")
    parser.add_argument("-c", "--conversation")
    parser.add_argument("-n", "--max-restarts", type=int, default=0)
    parser.add_argument("-d", "--delay", type=float, default=2)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--diagnose", action="store_true", help="Report readiness without typing or restarting")
    parser.add_argument("--freebuff", help="Path to the native freebuff.exe")
    args = parser.parse_args()
    native = CONFIG / "freebuff.exe"
    exe = shutil.which(args.freebuff or (str(native) if native.is_file() else "freebuff.exe"))
    if not exe or Path(exe).suffix.lower() != ".exe":
        parser.error("Run Freebuff CLI once and sign in first, or pass --freebuff PATH_TO_EXE.")
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        parser.error("Run from a Windows terminal without redirection.")
    if args.cwd or args.conversation:
        cwd = (args.cwd or Path.cwd()).resolve()
        chat = args.conversation or select_conversation(cwd)
    elif not args.pick and not getattr(sys, "frozen", False) and Path(__file__).with_suffix(".local.json").exists():
        local = json.loads(Path(__file__).with_suffix(".local.json").read_bytes())
        cwd, chat = Path(local["cwd"]), local["chat"]
    else:
        cwd, chat = select_chat()
    if not chat or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", chat):
        parser.error("Provide the chat folder name with -c for this project.")
    messages = CONFIG / "projects" / cwd.name / "chats" / chat / "chat-messages.json"
    if not cwd.is_dir() or not messages.is_file():
        parser.error(f"Check Freebuff, workspace {cwd} and chat {messages}")
    if args.max_restarts < 0 or not 0 <= args.delay <= 86400:
        parser.error("Invalid restart limit or delay.")
    signal.signal(signal.SIGBREAK, signal.default_int_handler)
    signal.signal(signal.SIGINT, lambda *_: None)  # Ctrl+C belongs to Freebuff.
    cmd = [exe, "--cwd", str(cwd), "--continue", chat]
    count = 0
    while True:
        print(f"Auto-continue: {cwd} / {chat} | Ctrl+Break to stop", flush=True)
        proc = subprocess.Popen(cmd, cwd=cwd)
        try:
            watch(proc, messages, diagnose=args.diagnose)
        finally:
            if proc.poll() is None:
                proc.terminate()
            proc.wait()
        if args.diagnose or args.once or (args.max_restarts and count >= args.max_restarts):
            return proc.returncode
        count += 1
        print(f"Freebuff exited ({proc.returncode}). Restart #{count} in {args.delay}s.")
        time.sleep(args.delay)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("Auto-continue stopped.")
    except (OSError, ValueError, KeyError, con.error, SystemExit) as exc:
        if isinstance(exc, SystemExit) and not exc.code:
            raise
        if not isinstance(exc, SystemExit):
            print(f"Freebuff keepalive: {exc}", file=sys.stderr)
        if getattr(sys, "frozen", False) and sys.stdin.isatty():
            input("Press Enter to close.")
        sys.exit(1)
