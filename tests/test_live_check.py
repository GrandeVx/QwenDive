import asyncio
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import AsyncMock, Mock, patch

from mac import live_check


DEFAULT_TARGET = """uptime=100 absent
uptime=103 visible [600, 700, 800, 900]
uptime=105 absent
uptime=107 visible [100, 700, 300, 900]
uptime=109 absent
uptime=111 visible [400, 700, 600, 900]
uptime=113 absent
"""
DEFAULT_CLIENT = """uptime=100 W
uptime=103 C 700 800
uptime=105 W
uptime=107 C 200 800
uptime=109 W
uptime=111 C 500 800
uptime=113 W
"""
TARGET = """uptime=100 absent event=empty
uptime=103 absent event=Continuo
uptime=105 visible [100, 700, 300, 900] event=relabel-Continua
uptime=107 visible [100, 700, 300, 900] event=status-added
uptime=109 visible [600, 700, 800, 900] event=moved
uptime=111 absent event=Continui
uptime=113 absent event=heading-Continua
"""
CLIENT = """uptime=100.1 W
uptime=103.1 W
uptime=105.1 C 200 800
uptime=107.25 C 200 800 (route=delta, inference 12 ms)
uptime=109 C 700 800 (route anchor, cached_tokens 321, prompt_tokens 456, inference 14 ms)
uptime=111.1 W
uptime=113.1 W
"""


def child(output):
    return Mock(returncode=0, communicate=AsyncMock(return_value=(output.encode(), None)),
                stdout=Mock(readline=AsyncMock(return_value=b"123\n")), wait=AsyncMock())


class LiveCheckTests(unittest.TestCase):
    def test_challenge_diagnostics(self):
        with redirect_stdout(io.StringIO()) as log:
            self.assertTrue(live_check.check(TARGET, CLIENT))
        self.assertIn("event=status-added", log.getvalue())
        self.assertIn("C 200 800 (route=delta, inference 12 ms) event-to-result 250 ms", log.getvalue())

    def test_stale_extra_or_missing_reply(self):
        for client in (CLIENT.replace("700 800", "200 800"),
                       CLIENT + "uptime=113.2 C 700 800\n",
                       CLIENT.replace("uptime=103.1 W", "")):
            with self.subTest(client=client), redirect_stdout(io.StringIO()):
                self.assertFalse(live_check.check(TARGET, client))

    def test_adaptive_requires_delta(self):
        self.assert_requires_delta("--adaptive")

    def test_anchor_requires_delta(self):
        self.assert_requires_delta("--anchor")

    def assert_requires_delta(self, flag):
        with patch("sys.argv", ["live_check.py", flag]), patch("mac.live_check.capture") as capture, \
                redirect_stderr(io.StringIO()) as log, self.assertRaises(SystemExit) as error:
            live_check.main()
        self.assertEqual(error.exception.code, 2)
        self.assertIn(f"{flag} requires --delta", log.getvalue())
        capture.assert_not_called()

    def test_cli_forwarding(self):
        for flags in ([], ["--stream"], ["--delta"], ["--delta", "--anchor"], ["--challenge", "--stream", "--delta"],
                      ["--delta", "--adaptive"], ["--stream", "--delta", "--anchor", "--adaptive"],
                      ["--micro", "--stream", "--delta", "--adaptive"]):
            outputs = (TARGET, CLIENT) if "--challenge" in flags else (DEFAULT_TARGET, DEFAULT_CLIENT)
            children = [child(output) for output in outputs]
            with self.subTest(flags=flags), patch("sys.argv", ["live_check.py", *flags]), \
                    patch("asyncio.create_subprocess_exec", side_effect=children) as launch, \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(live_check.main(), 0)
                draw, client = launch.call_args_list
                scene_flags = {"--challenge", "--micro"}
                self.assertEqual(draw.args[2:], tuple(f for f in flags if f in scene_flags))
                self.assertEqual(client.args[2:], ("--window", "123", "--seconds", "14",
                                 "--interval-ms", "200", "--max-edge", "720",
                                 *(f for f in flags if f not in scene_flags)))

    def test_timeout_reaps_children(self):
        target, client = child(TARGET), child(CLIENT)
        target.returncode = client.returncode = None
        client.communicate.side_effect = asyncio.TimeoutError
        with patch("asyncio.create_subprocess_exec", side_effect=[target, client]), \
                self.assertRaises(asyncio.TimeoutError):
            asyncio.run(live_check.capture(200, 720, challenge=True))
        for process in (target, client):
            process.kill.assert_called_once()
            process.wait.assert_awaited_once()
