import unittest

from lab.precision_check import CASES, correct, score


class PrecisionTest(unittest.TestCase):
    def setUp(self):
        self.rows = []
        for i, (profile, cases) in enumerate(CASES):
            for name, _, _, targets, _ in cases:
                words = {"pin": "NOTE|Lily Adams", "erase": "ERASE"}.get(name, ", ".join(targets))
                self.rows.append(dict(session=i, profile=profile, turn=name, digest=name,
                                      mode="bf16", projections=0, ms=50, end=bool(words), text=words))

    def test_strict_commands_and_distractors(self):
        self.assertFalse(correct("erase", "ERASE.", []))
        self.assertFalse(correct("pin", "NOTE|Lily Adams.", ["Lily Adams"]))
        self.assertFalse(correct("quiet", "Okay", []))
        self.assertFalse(correct("one", "Lily Adams or Nora Scott", ["Nora Scott"]))
        self.assertEqual(score(self.rows, self.rows)["matches"], 11)

    def test_missing_end_rejects_command(self):
        original = self.rows[-1]
        rows = self.rows[:-1]+[dict(original, end=False)]
        self.assertFalse(score(self.rows,rows)["turns"]["erase"]["match"])

    def test_incomplete_or_unmatched_inputs(self):
        with self.assertRaises(ValueError):
            score(self.rows, self.rows[:-1])
        with self.assertRaises(ValueError):
            score(self.rows, self.rows[::-1])
        with self.assertRaises(ValueError):
            score(self.rows, [dict(r, mode=str(i)) for i,r in enumerate(self.rows)])

    def test_interruption_switches_on_first_partial(self):
        import io
        from unittest.mock import Mock, patch
        from lab.precision_check import interruption

        for initial, answer, expected in [
            ("Lily Adams,", "David Day", True),
            ("Lily Adams,", " James Cole, Nora Scott. David Day.", False),
            ("Lily Adams,", " James Cole, Nora Scott.", False),
            ("", "David Day", False),
        ]:
            link = Mock(block_ms=1000)
            link.push.side_effect = [dict(text=text, listen=False, end=False) for text in (initial, answer)]
            with patch("lab.precision_check.frame", return_value=b"frame"):
                self.assertEqual(interruption(link, "default", bytes(32000), bytes(32000), io.StringIO()), expected)
            self.assertEqual(link.push.call_count, 2 if initial else 1)
