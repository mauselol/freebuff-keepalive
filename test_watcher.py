import runpy
from pathlib import Path
from unittest.mock import Mock, patch

fb = runpy.run_path(str(Path(__file__).with_name("freebuff-keepalive.py")))
watch = fb["watch"]
view = "│  " + fb["EMPTY"] + " │\nChat: test"
assert fb["ready"](view)
assert fb["ready"](view.replace("Enter", "▍Enter"))
assert fb["ready"]("│ continue▍ │\nChat: test", True)
assert not fb["ready"](view + "\nAllow once")
assert not fb["ready"](view.replace("Enter", "draft Enter"))
assert not fb["ready"](view.replace("Chat:", ""))

for diagnose in (True, False):
    proc, messages, send = Mock(), Mock(), Mock()
    proc.poll.side_effect = [None] * 10 + [0]
    messages.stat.side_effect = [Mock(st_mtime_ns=i) for i in range(12)]
    messages.read_bytes.return_value = b'[{"id":"one","variant":"ai","isComplete":true}]'
    clock = Mock()
    clock.monotonic.side_effect = range(20)
    console = Mock()
    screen = lambda: "│ continue▍ │\nChat: test" if send.called else view
    with patch.dict(watch.__globals__, time=clock, screen=screen, send=send, con=console):
        watch(proc, messages, diagnose=diagnose)
    if diagnose:
        send.assert_not_called()
        console.SetConsoleTitle.assert_called_with("Diagnostic: Ready; no input sent")
    else:
        assert [c.args[0] for c in send.call_args_list] == ["continue", "\r"]
