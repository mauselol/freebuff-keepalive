# Freebuff Keepalive

An unofficial Windows console helper that reopens a saved Freebuff CLI chat and types `continue` after an assistant turn finishes. Freebuff stays visible in the terminal.

**Use only with tasks you want to run repeatedly.** A completed answer can trigger another turn even when the task is done. This can consume usage and cause further changes in your workspace. Monitor the session. The helper does not grant extra usage or override Freebuff's limits.

## Windows x64

1. Install Freebuff CLI, sign in, and start a chat in your project. Close that Freebuff session before starting the helper.
2. **Security notice:** A Windows Defender detection was reported for the unsigned v0.1.0 executable. Do not run or restore it while the report is unresolved. The source changes below are not in that release.
3. When using reviewed source, choose a recent workspace or enter its full path, then choose a saved chat by number. Automation starts immediately unless `--diagnose` is used.
4. **Press Ctrl+Break or close the terminal to stop.** Ctrl+C goes to Freebuff and may interrupt only the current turn.

The helper looks for a completed assistant message in the local chat file and a stable, empty input field for five seconds. It types `continue`, checks the draft, and presses Enter. It also recognizes some session-ended notices. It restarts after **any** CLI exit by default.

## Options

```powershell
.\Freebuff-Keepalive.exe --cwd "C:\Projects\Example" --once
.\Freebuff-Keepalive.exe --cwd "C:\Projects\Example" -c CHAT_FOLDER_NAME -n 3 -d 5
```

`--once` disables restarts, not automatic messages. `-n` limits restarts (0 means unlimited); `-d` sets the delay in seconds (default 2). Use `--freebuff` to specify the native `freebuff.exe`, not the npm `.cmd` shim. The helper reads `%USERPROFILE%\.config\manicode` or `FREEBUFF_CONFIG_DIR`.

## Run or build from source

On Windows with Python 3.13:

```powershell
py -3.13 -m pip install pywin32
py -3.13 freebuff-keepalive.py --diagnose
```

Diagnostic mode opens Freebuff but never types or restarts it. Check the console title for the current reason or exit Freebuff normally to print the last diagnostic. For automation, replace `--diagnose` with `--pick`.

To build the standalone executable:

```powershell
py -3.13 -m pip install pyinstaller
py -3.13 -m PyInstaller --onefile --console --name Freebuff-Keepalive freebuff-keepalive.py
```

## Limitations

Experimental. Developed against Freebuff CLI 0.2.39 in English. Detection depends on the console layout and local chat format. A different version, narrow terminal, active session elsewhere, or approval dialog may prevent continuation. Use a separate console for each chat. Avoid workspaces with identical folder names because Freebuff's local lookup uses the folder name.

Simulated repeated turns passed. Live draft detection worked in an earlier test but failed in the latest retest with another instance open. Live submission, session expiry, and operation on a second PC are not verified.
