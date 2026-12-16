import unittest
from unittest.mock import Mock, call, patch

from lab import webkit


class WebKitTests(unittest.TestCase):
    @patch("lab.webkit.subprocess.Popen")
    @patch("lab.webkit.select.select", return_value=([1], [], []))
    @patch("lab.webkit.os.read", side_effect=[b"REA", b"DY\n", b"[100,80]\n", b"OK\n", b""])
    def test_partial_reply_and_eof(self, read, select, popen):
        process = popen.return_value.__enter__.return_value
        with webkit.webkit("file:///studio", 100, 80) as browser:
            self.assertEqual(browser.size(), (100, 80))
            browser.click(20, 40)
            with self.assertRaises(EOFError):
                browser.png()
        self.assertEqual(process.stdin.write.call_args_list, [
            call(b"SIZE\n"), call(b"CLICK 20 40\n"), call(b"PNG\n"), call(b"QUIT\n")])
        process.stdin.close.assert_called_once()

    @patch("lab.webkit.select.select", return_value=([], [], []))
    def test_timeout(self, select):
        process = Mock()
        with self.assertRaises(TimeoutError):
            webkit.WebKit(process).request()
        process.kill.assert_called_once()
