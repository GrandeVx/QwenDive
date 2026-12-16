import tempfile
import unittest
from pathlib import Path

from native.diagnostics.report import LISTEN, SPEAK, compare, generated, load, study


class LogitTests(unittest.TestCase):
    def test_speak_can_be_empty(self):
        rows = [dict(top=SPEAK, text=" "), dict(top=LISTEN, text=""), dict(top=151667, text="<think>")]
        self.assertEqual(generated(rows), dict(listen=1, speak=1, other=1, text_blocks=1, speak_without_text=1))

    def test_raw_top_can_differ_from_binary_preference(self):
        original = [dict(step=1, top=SPEAK, listen=1, speak=3, text="hi")]
        replay = [dict(step=1, top=151718, listen=2, speak=1)]
        diff = compare(original, replay)
        self.assertEqual((diff["changed"], diff["speak_to_listen"], diff["gap_shift"]), (1, 0, -3))
        with self.assertRaises(ValueError):
            compare(original, [])

    def test_rejects_bad_logits(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/"test.jsonl"
            for data in ("", '{"listen": NaN, "speak": 2}'):
                path.write_text(data)
                with self.assertRaises(ValueError):
                    load(path)

    def test_published_replay(self):
        directory = Path(__file__).resolve().parents[1]/"results/logits"
        report = study(directory, 500)
        self.assertEqual(report["reference"]["speak_without_text"], 37)
        self.assertEqual(report["paired"]["all_native"]["changed"], 11)
        self.assertEqual(report["scenes"]["search"]["first_raw_difference"], 9)
        self.assertEqual(report["scenes"]["search"]["first_text_difference"], 3)
        self.assertEqual(report["audio_100ms"]["changed"], 5)
        self.assertEqual(report["audio_100ms"]["upstream_cadence_changes"], 8)
        self.assertEqual(study(directory, 1000)["steps"], 37)
