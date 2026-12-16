import subprocess
import unittest
from pathlib import Path
from unittest.mock import call, patch

from lab import safari_fixture as fixture


URL = Path("fixtures/accounts/index.html").resolve().as_uri() + "?seed=42&run=a"


class SafariTests(unittest.TestCase):
    def setUp(self):
        for name in ("subprocess.Popen", "socket.socket"):
            mock = patch("lab.safari_fixture." + name)
            self.addCleanup(mock.stop)
            setattr(self, name.split(".")[-1], mock.start())
        self.socket.return_value.__enter__.return_value.getsockname.return_value = ("127.0.0.1", 43210)
        self.driver = self.Popen.return_value
        self.driver.poll.return_value = None
        requests = patch("lab.safari_fixture._request")
        self.addCleanup(requests.stop)
        self.request = requests.start()
        self.request.side_effect = [{"ready": True}, {"sessionId": "own"}, None, None]

    def test_run(self):
        with fixture.safari(URL, 900, 600) as browser:
            self.assertEqual(self.Popen.call_args.args[0], ["/usr/bin/safaridriver", "-p", "43210"])
            self.socket.return_value.__enter__.return_value.bind.assert_called_once_with(("127.0.0.1", 0))
            self.assertEqual(self.request.call_args_list[-2:], [
                call(43210, "POST", "/session/own/window/rect", {"width": 900, "height": 600}),
                call(43210, "POST", "/session/own/url", {"url": URL}),
            ])
            self.request.side_effect = [URL, [897, 522], URL, "iVBORw==", URL, None,
                                        URL, None, URL, {"changes": []}, None]
            self.assertEqual(browser.size(), (897, 522))
            self.assertEqual(self.request.call_args.args[3]["script"], "return [window.innerWidth, window.innerHeight]")
            self.assertEqual(browser.png(), b"\x89PNG")
            browser.click(238, 101)
            _, method, path, body = self.request.call_args.args
            self.assertEqual((method, path), ("POST", "/session/own/actions"))
            self.assertEqual(body["actions"][0]["actions"], [
                {"type": "pointerMove", "origin": "viewport", "duration": 0, "x": 238, "y": 101},
                {"type": "pointerDown", "button": 0}, {"type": "pointerUp", "button": 0},
            ])
            browser.reload()
            self.request.assert_called_with(43210, "POST", "/session/own/refresh", {})
            self.assertEqual(browser.state(), {"changes": []})
            self.assertEqual(self.request.call_args.args[3]["script"], "return window.snapshot()")
        self.request.assert_called_with(43210, "DELETE", "/session/own", timeout=3)
        self.driver.terminate.assert_called_once()
        self.driver.wait.assert_called_once_with(timeout=3)

    def test_reject_before_launch(self):
        for url in ("https://example.org", "file:///tmp/index.html", URL + "#other",
                    URL.split("?")[0] + ".bak", URL + "\n"):
            with self.subTest(url=url), self.assertRaises(ValueError), fixture.safari(url, 800, 600):
                self.fail()
        self.Popen.assert_not_called()

    def test_guard_every_operation(self):
        with fixture.safari(URL, 800, 600) as browser:
            self.request.side_effect = None
            self.request.return_value = "about:blank"
            for action in (browser.png, browser.size, browser.state, browser.reload, lambda: browser.click(1, 2)):
                self.request.reset_mock()
                with self.assertRaisesRegex(RuntimeError, "left"):
                    action()
                self.request.assert_called_once_with(43210, "GET", "/session/own/url")
            with self.assertRaises(TypeError):
                browser.click(1.5, 2)

    def test_failed_navigation_and_stuck_process(self):
        self.request.side_effect = [{"ready": True}, {"sessionId": "own"}, None,
                                    RuntimeError("navigation failed"), OSError()]
        self.driver.wait.side_effect = [subprocess.TimeoutExpired("driver", 3), 0]
        with self.assertRaisesRegex(RuntimeError, "navigation failed"), fixture.safari(URL, 800, 600):
            self.fail()
        self.request.assert_called_with(43210, "DELETE", "/session/own", timeout=3)
        self.driver.kill.assert_called_once()
        self.assertEqual(self.driver.wait.call_count, 2)

    def test_run_failure_keeps_original_error(self):
        with self.assertRaisesRegex(ValueError, "scoring"), fixture.safari(URL, 800, 600):
            self.request.side_effect = RuntimeError("session gone")
            raise ValueError("scoring")
        self.request.assert_called_with(43210, "DELETE", "/session/own", timeout=3)
        self.driver.terminate.assert_called_once()

    def test_startup_diagnostic(self):
        def exited(args, stdout, stderr):
            stdout.write(b"driver startup failed")
            self.driver.poll.return_value = 1
            return self.driver

        self.Popen.side_effect = exited
        with self.assertRaisesRegex(RuntimeError, "driver startup failed"), fixture.safari(URL, 800, 600):
            self.fail()
        self.request.assert_not_called()

    def test_timeout_without_session(self):
        with patch("lab.safari_fixture.time.monotonic", side_effect=[0, 11]), self.assertRaises(TimeoutError):
            with fixture.safari(URL, 800, 600):
                self.fail()
        self.request.assert_not_called()
        self.driver.terminate.assert_called_once()

    def test_driver_error(self):
        self.request.side_effect = [{"ready": True}, RuntimeError("Allow Remote Automation")]
        with self.assertRaisesRegex(RuntimeError, "Allow Remote Automation"), fixture.safari(URL, 800, 600):
            self.fail()
        self.assertEqual(self.request.call_count, 2)
        self.driver.terminate.assert_called_once()


class TransportTests(unittest.TestCase):
    @patch("lab.safari_fixture.HTTPConnection")
    def test_local_driver_error_preserved(self, connection):
        response = connection.return_value.getresponse.return_value
        response.status = 500
        response.read.return_value = b'{"value":{"message":"Allow Remote Automation"}}'
        with self.assertRaisesRegex(RuntimeError, "Allow Remote Automation"):
            fixture._request(43210, "POST", "/session", {})
        connection.assert_called_once_with("127.0.0.1", 43210, timeout=30)
        connection.return_value.close.assert_called_once()
