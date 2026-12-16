import hashlib
import json
import math
import unittest

from lab import calibrate as c


def logs(p, mass=.8):
    return {"C": math.log(p * mass), "W": math.log((1-p) * mass * .6),
            "?": math.log((1-p) * mass * .4)}


def samples():
    for split in c.SPLITS:
        for expected, p in (("C", .96), ("W", .6)):
            case = split + expected
            yield dict(split=split, case_id=case, seed=1, variant="button", label="OK",
                       expected=expected, reply="C", logprobs=logs(p),
                       cached_tokens=12 if expected == "W" else 0, wall_ms=10 if expected == "W" else 5,
                       image_hash=hashlib.sha256(case.encode()).hexdigest())


def report(rows):
    return c.report(map(json.dumps, rows))


class CalibrationTests(unittest.TestCase):
    def test_partial_run(self):
        with self.assertRaisesRegex(ValueError, "holdout requires 600"):
            c.report(map(json.dumps, samples()), (2, 600))

    def test_leakage_and_missing_classes(self):
        rows = list(samples())
        for key in ("case_id", "image_hash"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                duplicate = rows[0][key]
                if key == "image_hash":
                    duplicate = duplicate.upper()
                report(rows[:-1] + [dict(rows[-1], **{key: duplicate})])
        with self.assertRaises(ValueError):
            report(rows[:-1])

    def test_validation(self):
        rows = list(samples())
        for change in (dict(wall_ms=math.nan), dict(wall_ms=-1), dict(seed=True),
                       dict(cached_tokens=None), dict(cached_tokens=-1), dict(error="timeout"),
                       dict(logprobs={"C": -1}), dict(logprobs=dict(logs(.5), C=-math.inf)),
                       dict(logprobs=dict(logs(.5), C=True)), dict(logprobs=logs(.5, 1.5))):
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "line 1"):
                report([dict(rows[0], **change)] + rows[1:])

    def test_scores(self):
        scores = c.score(logs(.8, .3))
        for key, value in dict(p_C=.8, p_W=.12, p_uncertain=.08, mass=.3, margin=.68).items():
            self.assertAlmostEqual(scores[key], value)
        tiny = c.score({"C": -1001, "W": -1002, "?": -1000})
        self.assertLess(tiny["margin"], 0)
        self.assertEqual(tiny["mass"], 0)

    def test_holdout_independence_and_report(self):
        rows = list(samples())
        before = report(rows)
        rows[-1]["logprobs"] = logs(.9999)
        after = report(rows)
        self.assertEqual(before["selected_thresholds"], after["selected_thresholds"])
        self.assertEqual(before["calibration"], after["calibration"])
        self.assertEqual(after["selected_thresholds"], dict(reject_all=False, min_p_C=.75, min_mass=0))
        self.assertEqual(after["holdout"]["gated"]["fp"], 1)
        split = before["holdout"]
        self.assertEqual(split["conditional_sweep"][0], dict(min_p_C=.9, tp=1, fp=0, verify=1))
        self.assertEqual(split["uncertain"], 0)
        self.assertEqual(split["wall_ms"], dict(p50=5, p95=10))
        self.assertEqual(split["reused"], 1)
        self.assertEqual(split["raw"]["fp"], 1)
        self.assertAlmostEqual(split["raw"]["false_C"]["p_C"]["p50"], .6)
        gated = split["gated"]
        self.assertEqual((gated["tp"], gated["fp"], gated["verify"]), (1, 0, 1))
        self.assertEqual(gated["negatives_by_variant"]["button"], dict(n=1, fp=0, verify=1))
        self.assertAlmostEqual(gated["fpr_wilson_upper_95"], .73013, places=5)

    def test_mass_gate_and_fpr_boundary(self):
        pos, neg = c.load(map(json.dumps, samples()))["calibration"]
        neg.update(c.score(logs(.99, .05)))
        self.assertEqual(c.fit([pos, neg]), (0, .1))
        wait = dict(neg, reply="W")
        self.assertEqual(c.fit([pos, neg] + [wait] * 199), (0, .1))  # prefer fewer FP
        neg.update(c.score(logs(.99)))
        self.assertIsNone(c.fit([pos, neg] + [wait] * 198))
        self.assertEqual(c.fit([pos, neg] + [wait] * 199), c.RAW)

    def test_no_clicks(self):
        rows = list(samples())
        for row in rows:
            row["reply"] = "?" if row["expected"] == "C" else "W"
        result = report(rows)
        self.assertTrue(result["selected_thresholds"]["reject_all"])
        gated = result["holdout"]["gated"]
        self.assertEqual((gated["tp"], gated["fp"], gated["verify"]), (0, 0, 1))
        self.assertIsNone(gated["true_C"]["margin"]["p50"])
        self.assertEqual(c.decision(dict(reply="C"), None), "VERIFY")
        self.assertEqual(c.decision(dict(reply="?"), c.RAW), "VERIFY")


if __name__ == "__main__":
    unittest.main()
