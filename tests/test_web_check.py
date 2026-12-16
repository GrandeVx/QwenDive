import io
import json
import re
import unittest
from contextlib import nullcontext
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

from PIL import Image

from lab import web_check


NAME = "Mario Rossi"
STATUS = "Da pagare"
BEFORE = {"accounts": [{"id": "1", "name": NAME, "status": "Pagato"},
                       {"id": "2", "name": "Mario Russo", "status": "Sospeso"}], "changes": []}
AFTER = deepcopy(BEFORE)
AFTER["accounts"][0]["status"] = STATUS
AFTER["changes"].append({"id": "1", "from": "Pagato", "to": STATUS})


def png(color):
    data = io.BytesIO()
    Image.new("RGB", (200, 160), color).save(data, "PNG")
    return data.getvalue()


class WebKitTests(unittest.TestCase):
    @patch("lab.web_check.subprocess.Popen")
    @patch("lab.web_check.select.select", return_value=([1], [], []))
    @patch("lab.web_check.os.read", side_effect=[b"REA", b"DY\n", b"[100,80]\n", b"OK\n", b""])
    def test_partial_reply_and_eof(self, read, select, popen):
        process = popen.return_value.__enter__.return_value
        with web_check.webkit(web_check.FIXTURE + "?seed=42&run=a", 100, 80) as browser:
            self.assertEqual(browser.size(), (100, 80))
            browser.click(20, 40)
            with self.assertRaises(EOFError):
                browser.png()
        self.assertEqual(process.stdin.write.call_args_list, [
            call(b"SIZE\n"), call(b"CLICK 20 40\n"), call(b"PNG\n"), call(b"QUIT\n")])
        process.stdin.close.assert_called_once()

    @patch("lab.web_check.select.select", return_value=([], [], []))
    def test_timeout(self, select):
        process = Mock()
        with self.assertRaises(TimeoutError):
            web_check.WebKit(process).request()
        process.kill.assert_called_once()


class WebCheckTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.output = Path(folder.name) / "run"
        self.driver = Mock()
        self.driver.png.return_value = png("white")
        self.driver.size.return_value = (100, 80)
        self.driver.state.side_effect = [BEFORE, AFTER]
        for target in ("time.sleep", "safari", "webkit", "next_action", "verify_completion"):
            mock = patch("lab.web_check." + target)
            self.addCleanup(mock.stop)
            setattr(self, target.split(".")[-1], mock.start())
        for launch in (self.safari, self.webkit):
            launch.return_value = nullcontext(self.driver)

    def invoke(self, actions, *args):
        self.next_action.side_effect = actions
        with patch("sys.stdout", new=io.StringIO()):
            self.code = web_check.main(["--output", str(self.output), *args])
        self.summary = json.loads((self.output / "summary.json").read_text())
        self.rows = [json.loads(line) for line in (self.output / "trace.jsonl").read_text().splitlines()]

    def test_viewport_mapping_and_model_boundary(self):
        def click(x, y):
            row = json.loads((self.output / "trace.jsonl").read_text())
            self.assertEqual(row["pixel"], [x, y])

        self.driver.click.side_effect = click
        self.invoke(["C 500 1000", "W", "F"], "--seed", "-7")
        url, width, height = self.safari.call_args.args
        self.assertRegex(url, rf"^{re.escape(web_check.FIXTURE)}\?seed=-7&run=[0-9a-f]+$")
        self.assertEqual((width, height), (1120, 740))
        self.driver.click.assert_called_once_with(50, 79)
        self.assertEqual(self.code, 0)
        self.assertEqual(self.driver.method_calls[0], call.state())
        self.assertEqual(self.driver.method_calls[-2:], [call.reload(), call.state()])
        self.assertEqual(self.driver.state.call_count, 2)
        goal = "Modifica l’account di Mario Rossi segnandolo come «Da pagare»."
        history = []
        self.assertEqual(len(self.rows), 3)
        for row, invocation in zip(self.rows, self.next_action.call_args_list):
            self.assertEqual((self.output / row["image"]).read_bytes(), png("white"))
            self.assertEqual(invocation, call(png("white"), goal, history, 1280))
            self.assertIn("ms", row)
            history.append(row["action"])

    def test_false_completion(self):
        self.driver.state.side_effect = [BEFORE, BEFORE]
        self.invoke(["F"], "--browser", "webkit")
        self.webkit.assert_called_once()
        self.assertTrue(self.summary["model_completed"])
        self.assertFalse(self.summary["state_ok"])
        self.assertEqual(self.code, 1)

    def test_check_first_does_not_override_model_or_leak_state(self):
        self.driver.state.side_effect = [BEFORE, BEFORE]
        self.invoke(["F"], "--check-first")
        self.assertEqual(self.next_action.call_args.kwargs, {"check_first": True})
        self.assertTrue(self.summary["check_first"])
        self.assertFalse(self.summary["state_ok"])
        self.assertEqual(self.code, 1)

    def test_blocked_despite_persisted_change(self):
        self.invoke(["B"])
        self.assertFalse(self.summary["model_completed"])
        self.assertTrue(self.summary["state_ok"])
        self.assertEqual(self.code, 1)

    def test_stale_pixels(self):
        self.driver.png.side_effect = [png("white"), png("black")]
        self.invoke(["C 1 1"])
        self.assertEqual(self.summary["stop"], "stale")
        self.driver.click.assert_not_called()

    def test_resize(self):
        self.driver.size.side_effect = [(100, 80), (80, 100)]
        self.invoke(["C 1 1"])
        self.assertEqual(self.summary["stop"], "stale")
        self.driver.click.assert_not_called()

    def test_invalid_action(self):
        self.invoke(["C 1001 0"])
        self.assertEqual(self.rows[0]["action"], "C 1001 0")
        self.assertEqual(self.summary["stop"], "error")
        self.driver.click.assert_not_called()
        self.driver.reload.assert_called_once()

    def test_repeat(self):
        self.invoke(["C 0 0"] * 3)
        self.assertEqual(self.summary["stop"], "repeat")
        self.assertEqual(self.driver.click.call_args_list, [call(0, 0)] * 2)

    def test_intent_is_history_only(self):
        self.invoke(["C Arbitrary text|250 500", "F"], "--intent", "--memory")
        self.driver.click.assert_called_once_with(25, 40)
        self.assertEqual(self.rows[0]["intent"], "Arbitrary text")
        self.assertIn("Arbitrary text", self.next_action.call_args.args[2][0])
        self.assertEqual(self.rows[0]["action"], "C 250 500")

    def test_verify_initial_completion(self):
        self.verify_completion.return_value = "Y"
        self.invoke([], "--verify")
        self.next_action.assert_not_called()
        self.driver.click.assert_not_called()
        self.assertEqual(self.rows[0]["verifier"], "Y")
        self.assertEqual(self.summary["stop"], "F")

    def test_verify_before_each_action_and_include_latency(self):
        self.verify_completion.side_effect = ["N", "Y"]
        with patch("lab.web_check.time.monotonic", side_effect=[1, 1.75, 2, 2.5]):
            self.invoke(["C 10 20"], "--verify", "--memory")
        self.assertEqual([r["ms"] for r in self.rows], [750, 500])
        self.assertEqual([r["verifier"] for r in self.rows], ["N", "Y"])
        self.assertEqual([r["action"] for r in self.rows], ["C 10 20", "F"])
        self.driver.click.assert_called_once_with(1, 1)
        self.assertEqual(self.verify_completion.call_args_list,
                         [call(png("white"), self.summary["goal"], 1280)] * 2)

    def test_unverified_finish_is_blocked(self):
        self.verify_completion.return_value = "N"
        self.invoke(["F"], "--verify")
        self.assertEqual(self.rows[0]["original_action"], "F")
        self.assertEqual(self.rows[0]["action"], "B")
        self.assertEqual(self.summary["stop"], "B")
        self.assertFalse(self.summary["model_completed"])

    def test_memory_blocks_same_pixel_on_return(self):
        white, black = png("white"), png("black")
        self.driver.png.side_effect = [white, white, white, white, black, black, white]
        self.invoke(["C 0 0", "C 10 0", "C 0 0", "C 9 0"], "--memory")
        self.assertEqual(self.driver.click.call_args_list, [call(0, 0), call(1, 0), call(0, 0)])
        self.assertEqual(self.summary["stop"], "B")
        self.assertEqual(self.rows[-1]["original_action"], "C 9 0")
        self.assertNotIn("pixel", self.rows[-1])
        request = self.next_action.call_args
        self.assertIn(self.rows[0]["screen"], request.kwargs["context"])
        for row, entry, outcome in zip(self.rows[1:], request.args[2],
                                       ("unchanged", "changed", "revisited")):
            self.assertEqual(row["previous_outcome"], outcome)
            self.assertTrue(entry.endswith("-> " + outcome))
        self.verify_completion.assert_not_called()

    def test_memory_allows_same_click_on_three_different_screens(self):
        self.driver.png.side_effect = [png(c) for c in ("red", "red", "blue", "blue",
                                                        "green", "green", "white")]
        self.invoke(["C 0 0"] * 3 + ["F"], "--memory")
        self.assertEqual(self.driver.click.call_count, 3)
        self.assertEqual(self.summary["stop"], "F")

    def test_limit_and_no_overwrite(self):
        self.invoke(["W"], "--steps", "1")
        self.assertEqual(self.summary["stop"], "limit")
        with patch("sys.stderr", new=io.StringIO()), self.assertRaises(SystemExit):
            self.invoke(["F"])
        self.safari.assert_called_once()

    def test_reject_other_changes_or_bad_audit(self):
        for field in ("other", "extra", "wrong", "missing"):
            after = deepcopy(AFTER)
            if field == "other":
                after["accounts"][1]["status"] = STATUS
            elif field == "extra":
                after["changes"] *= 2
            elif field == "wrong":
                after["changes"][0]["id"] = "2"
            else:
                after["changes"].clear()
            self.assertFalse(web_check.evaluate(BEFORE, after, NAME, STATUS), field)
        self.assertTrue(web_check.evaluate(AFTER, AFTER, NAME, STATUS))
        self.assertFalse(web_check.evaluate(AFTER, BEFORE, NAME, STATUS))


if __name__ == "__main__":
    unittest.main()
