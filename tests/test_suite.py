import json
import unittest
from pathlib import Path

from native.diagnostics.report import substitution
from native.diagnostics.suite import dialogue, evaluate

RESULTS = Path(__file__).resolve().parents[1]/"results"


class SuiteTests(unittest.TestCase):
    def setUp(self):
        self.data = json.loads((RESULTS/"fidelity.json").read_text())

    def test_fixed_history_substitution(self):
        def tokens(*ids):
            return [dict(top=t) for t in ids]
        ref, baseline = tokens(1, 1, 1, 1), tokens(1, 2, 2, 1)
        self.assertEqual(substitution(ref, baseline, tokens(2, 1, 3, 1)),
                         dict(switched=3, lost=1, restored=1, different_mismatch=1))
        with self.assertRaises(ValueError):
            substitution(ref, baseline, tokens(1))

    def test_missing_text_and_unfinished_answers_stay_in_denominator(self):
        q = self.data["questions"]
        q[0]["native"].update(text="", fragments=[])
        q[1]["reference"]["ends"] = []
        q[2]["native"].update(ends=[0, 7])
        q[2]["reference"].update(ends=[0])
        report = dialogue(self.data)
        self.assertEqual(report["completion_retention"], 15/16)
        score = report["completed_windows"]
        self.assertEqual(score["reference_only"], [5])
        self.assertEqual(score["native_only"], [14])
        self.assertEqual(score["neither"], [23])
        self.assertEqual(len(score["both"]), 15)

    def test_shared_silence_does_not_count_as_retention(self):
        for question in self.data["questions"]:
            for arm in ("native", "reference"):
                question[arm].update(text="", fragments=[], ends=[])
        self.data["differences"] = dict(text=[], listen=[], end=[])
        for group in ("before_first_drop", "from_first_drop"):
            counts = self.data[group]
            counts.update(same_listen=counts["free"], same_end=counts["free"],
                          exact_fragment=0, both_text=0, either_text=0)
        report = dialogue(self.data)
        self.assertIsNone(report["completion_retention"])
        self.assertEqual(len(report["completed_windows"]["neither"]), 18)

    def test_invalid_coverage(self):
        for key in ("controls", "questions", "native_drops"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                dialogue(dict(self.data, **{key: list(reversed(self.data[key]))}))
        self.data["differences"]["listen"].insert(0, 1)
        with self.assertRaises(ValueError):
            dialogue(self.data)

    def test_saved_evidence(self):
        report = evaluate(RESULTS/"logits", RESULTS/"fidelity.json", RESULTS/"density.json")
        self.assertEqual(report["numerical_ms"][500]["changed"], 4)
        self.assertEqual(report["substitutions_ms"][500]["vision"]["restored"], 1)
        self.assertEqual(report["visible_dialogue"]["free_steps"], 148)
        self.assertEqual(report["density_follow_up"], dict(trials=15, exact=14, read=8, points=0, hits=0))
        self.assertIn("hidden_recall", report["unmeasured"])
