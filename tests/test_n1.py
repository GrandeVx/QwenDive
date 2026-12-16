import copy
import json
import unittest
from pathlib import Path

from native.diagnostics.n1 import STEPS, check_pair, summary


class FixedHistoryTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        pos, retained = 8, 0
        for step in range(1, STEPS+1):
            # Synthetic fixed 80-token units, 19 removed at each high watermark.
            scores = dict(top=1, score=2, second=2, second_score=1, gap=1)
            drop = 1520 if pos+80 > 8000 else 0
            retained += 1-drop//80
            self.rows.append(dict(step=step, ids=[151706, 151718, 151684], forced=False,
                                  start=pos, drop=drop, end=pos+80-drop, retained=retained,
                                  reference=scores, native=scores.copy(), kl=0))
            pos += 80-drop

    def test_eviction_happens_after_the_decision(self):
        self.rows[99]["native"].update(top=2, second=1)
        self.rows[99]["forced"] = True
        self.rows[100]["native"].update(gap=-1)
        result = summary(self.rows)
        self.assertEqual(list(result["drops"]), [100, 119, 138, 157])
        self.assertEqual(result["drops"][100]["before"]["changed"], 1)
        self.assertEqual(result["drops"][100]["after"]["gap_mae"], .4)
        self.assertEqual(result["after_first"]["changed"], 0)
        self.assertEqual(result["unforced"]["changed"], 0)

    def test_corrupt_history_or_logits_stop_scoring(self):
        for name, value in (("start", 5), ("drop", 1599), ("retained", 1),
                            ("ids", [1, 2]), ("kl", float("nan")), ("step", 99)):
            rows = copy.deepcopy(self.rows)
            rows[99][name] = value
            with self.subTest(field=name), self.assertRaises(ValueError):
                summary(rows)
        with self.assertRaises(ValueError):
            summary(self.rows[:-1])

    def test_mismatched_comparison(self):
        trace = dict(input_sha256="a", rows=self.rows)
        comparison = dict(input_sha256="a", controls=[], reference_drops=[100, 119, 138, 157])
        check_pair(trace, comparison)
        for key, value in (("input_sha256", "b"), ("controls", [1]), ("reference_drops", [])):
            with self.subTest(key=key), self.assertRaises(ValueError):
                check_pair(trace, {**comparison, key: value})

    def test_published_pair(self):
        results = Path(__file__).resolve().parents[1]/"results"
        trace = json.loads((results/"n1.json").read_text())
        check_pair(trace, json.loads((results/"fidelity.json").read_text()))
        result = summary(trace["rows"])
        self.assertEqual(list(result["drops"]), [100, 120, 139, 159])
        self.assertEqual(result["all"]["changed"], 0)
        self.assertEqual(result["unforced"]["steps"], 148)
        self.assertEqual(result["peak_kl_step"], 119)
        self.assertEqual(result["forced_raw_speak"], dict(reference=[61, 147], native=[61, 147]))
