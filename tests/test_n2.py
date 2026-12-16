import json
import unittest
from pathlib import Path

from native.diagnostics.n2 import summary

RESULTS = Path(__file__).resolve().parents[1]/"results"


class TokenTests(unittest.TestCase):
    def setUp(self):
        self.trace = json.loads((RESULTS/"n1.json").read_text())
        self.data = {**self.trace, "rows": [], "bf16_policy": dict(choices=405, policy_changes=[])}
        for ref in self.trace["rows"]:
            run = dict(ids=list(ref["ids"]), end=ref["end"], drop=ref["drop"], text="")
            pairs = []
            if not ref["forced"]:
                for j, token in enumerate(ref["ids"][:-1][:15]):
                    raw = token if j else ref["reference"]["top"]
                    if raw != token:
                        self.data["bf16_policy"]["policy_changes"].append([ref["step"], j, raw, token])
                    pairs.append([raw, token, raw, token, token])
            self.data["rows"].append(dict(step=ref["step"], pairs=pairs, reference="",
                                          free=run, visible={**run, "ids": list(run["ids"])},
                                          restore={**run, "ids": list(run["ids"])}))

    def test_denominators_exclude_mechanical_tokens(self):
        stats = summary(self.data, self.trace)
        self.assertEqual((stats["forced"], stats["capped"], stats["decisions"]), (24, 1, 405))
        self.assertEqual(stats["text_choices"], 184)
        self.assertEqual(stats["committed_changes"], [])
        self.assertEqual(stats["free"]["drops"], [100, 120, 139, 159])

    def test_separate_raw_policy_and_free_text(self):
        row = self.data["rows"][6]
        row["pairs"][1][2] = 123
        row["pairs"][2][3:] = [456, 456]
        row["free"]["ids"][2] = 456
        row["visible"]["ids"][1] = 789
        row["visible"]["text"] = "changed"
        stats = summary(self.data, self.trace)
        self.assertEqual(stats["raw_changes"], 1)
        self.assertEqual(stats["selected_changes"], 1)
        self.assertEqual(stats["text_changes"], 1)
        self.assertEqual(stats["visible"]["changed_steps"], [7])
        self.assertEqual(stats["visible"]["identical_answers"], 17)
        self.assertEqual(stats["free"]["changed_steps"], [7])
        self.assertEqual(stats["restore"]["changed_steps"], [])
        row["restore"]["ids"][2] = 456
        with self.assertRaises(ValueError):
            summary(self.data, self.trace)

    def test_reject_broken_coverage(self):
        with self.assertRaises(ValueError):
            summary(dict(self.data, history_sha256="changed"), self.trace)
        self.data["rows"][6]["pairs"].pop()
        with self.assertRaises(ValueError):
            summary(self.data, self.trace)

    def test_free_cache_and_forced_steps_checked(self):
        self.data["rows"][0]["free"]["ids"][0] = 151706
        with self.assertRaises(ValueError):
            summary(self.data, self.trace)
        self.data["rows"][0]["free"]["ids"][0] = 151705
        self.data["rows"][99]["visible"]["drop"] += 1
        with self.assertRaises(ValueError):
            summary(self.data, self.trace)

    def test_published_run(self):
        data = json.loads((RESULTS/"n2.json").read_text())
        stats = summary(data, self.trace)
        self.assertEqual((stats["decisions"], stats["text_choices"], stats["text_changes"]), (405, 184, 4))
        self.assertEqual(stats["committed_changes"][0], [7, 5, 13, 151718])
        self.assertEqual(stats["free"]["one_end"], 18)
        self.assertTrue(stats["visible"]["same_as_free"])
        self.assertEqual((stats["free"]["chars"], stats["restore"]["chars"]), (409, 689))
        self.assertEqual(stats["restore"]["identical_answers"], 8)
        self.assertEqual(stats["restore"]["changed_steps"][0], 16)
        earlier = json.loads((RESULTS/"fidelity.json").read_text())["questions"]
        for answer, prior in zip(stats["free"]["windows"], earlier):
            for key in ("reference", "native"):
                self.assertEqual(answer[key], prior[key]["text"])
