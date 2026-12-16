import io
import json
import tempfile
import unittest
import wave
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from lab import omni_check as omni
from omni.grammar import BOS, CHUNK, EOS, LISTEN, SPEAK, TURN, choices
from omni.report import report


def screenshot(color):
    data = io.BytesIO()
    Image.new("RGB", (4, 3), color).save(data, format="PNG")
    return data.getvalue()


class Browser:
    frame = screenshot("red")

    def __init__(self):
        self.clicks = []

    def png(self):
        return self.frame

    def size(self):
        return 1120, 740

    def click(self, x, y):
        self.clicks.append((x, y))


def decision(text="C 500 1000", **kwargs):
    return dict(dict(text=text, listen=False, end=True, audio_tokens=2), **kwargs)


class OmniTests(unittest.TestCase):
    def test_action_grammar(self):
        self.assertEqual(choices([]), [LISTEN, SPEAK])
        for action in ["F", "W", "B", "C 0 1000", "C 500 999", "C 1000 2"]:
            prefix = []
            for token in [SPEAK, BOS, *action, EOS, TURN, CHUNK]:
                self.assertIn(token, choices(prefix))
                prefix.append(token)
            self.assertLess(len(prefix), 20)
        for body in ("C 0", "C 10 0", "C 999", "C 1 101", "C 1000"):
            self.assertNotIn("1", choices([SPEAK, BOS, *body]))
        self.assertNotIn(EOS, choices([SPEAK, BOS, *"C 1 "]))

    def test_strict_execution(self):
        browser = Browser()
        for result, reply in [("invalid", decision("C 12 23\nF")), ("invalid", decision("C 1001 0")),
                              ("partial", decision(end=False)), ("listen", decision(listen=True)),
                              ("F", decision("F")), ("W", decision("W")), ("B", decision("B"))]:
            self.assertEqual(omni.apply(browser, browser.frame, reply, True), result)
        for result, flags in [("preview", (False,)), ("interrupted", (True, True)),
                              ("after_finish", (True, False, True))]:
            self.assertEqual(omni.apply(browser, browser.frame, decision(), *flags), result)
        self.assertEqual(omni.apply(browser, screenshot("green"), decision(), True), "stale")
        self.assertEqual(browser.clicks, [])
        self.assertEqual(omni.apply(browser, browser.frame, decision(), True), "click")
        self.assertEqual(browser.clicks, [(560, 739)])

    def test_native_audio_boundaries(self):
        utterances = [(500, "first"), (200, "last")]
        pcm, turns = omni.timeline(utterances, {"first": b"ab"*111, "last": b"cd"*81})
        self.assertEqual(pcm[16000:16222], b"ab"*111)
        self.assertEqual(pcm[22622:22784], b"cd"*81)
        self.assertEqual(turns[-1]["start_ms"], 22622/32)
        for period in omni.PERIODS:
            self.assertEqual(len(pcm) % (period*32), 0)

    def test_wav_validation(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "test.wav"
            for rate in (16000, 8000):
                with wave.open(str(path), "wb") as file:
                    file.setparams((1, 2, rate, 0, "NONE", "NONE"))
                    file.writeframes(b"ab"*rate)
                if rate == 16000:
                    self.assertEqual(omni.load_wav(path), b"ab"*rate)
                else:
                    with self.assertRaises(ValueError):
                        omni.load_wav(path)

    def test_no_text_leak_and_finish_guard(self):
        requests = []
        answers = iter([decision("F"), decision(), decision()])

        def request(**fields):
            requests.append(fields)
            return next(answers)

        trace = io.StringIO()
        browser = Browser()
        args = SimpleNamespace(mic=False, execute=True)
        rows = omni.stream(browser, request, args, 250, bytes(16000)+b"\x00\x10", trace)
        self.assertEqual([r["outcome"] for r in rows], ["F", "after_finish", "click"])
        self.assertEqual(rows, [json.loads(line) for line in trace.getvalue().splitlines()])
        self.assertEqual(len(browser.clicks), 1)
        for item in requests:
            self.assertEqual(set(item), {"op", "png", "pcm"})
            self.assertEqual(item["op"], "unit")
            self.assertEqual(len(omni.base64.b64decode(item["pcm"])), 8000)
        self.assertEqual(omni.summarize(rows, 250)["audio_tokens_s"], 8)

    def test_correction_retains_month_without_repeating_it(self):
        utterances, target = omni.SCENES["correction"]
        self.assertNotIn("marzo", utterances[-1][1])
        self.assertEqual((target.status, target.month), ("Pagata", "2026-03"))

    def test_recognition_scoring(self):
        self.assertEqual(omni.word_errors("Anzi no, quelle pagate.", "anzi NO quelle pagate"), (0, 4))
        self.assertEqual(omni.word_errors("Solo quelle scadute", "Quelle pagate"), (2, 3))

    def test_exact_replay_and_incomplete_report(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "replay").mkdir()
            status = omni.SCENES["status"][0][0][1]
            with wave.open(str(path / "clip-0.wav"), "wb") as file:
                file.setparams((1, 2, 16000, 0, "NONE", "NONE"))
                file.writeframes(b"ab"*100)
            data = dict(smoke=False, execute=True, seed=73, intents={},
                        recognition=[dict(reference=status, errors=0, words=5)],
                        trials=[dict(name="status", ms=500)])
            (path / "summary.json").write_text(json.dumps(data))
            self.assertEqual(omni.clips(path / "replay", ["status"], path)[status], b"ab"*100)
            with self.assertRaisesRegex(ValueError, "Incomplete suite"):
                report(path)

    def test_smoke_permissions(self):
        with patch("sys.stderr", io.StringIO()):
            for flags in (["--mic"], ["--suite", "--execute"]):
                with self.assertRaises(SystemExit):
                    omni.main(["--smoke"] + flags)


if __name__ == "__main__":
    unittest.main()
