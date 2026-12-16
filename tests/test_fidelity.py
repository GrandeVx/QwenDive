import unittest

from native.diagnostics.fidelity import compare


class FidelityTests(unittest.TestCase):
    def setUp(self):
        self.rows = []
        self.reference = []
        for i in range(1, 173):
            self.reference.append(dict(step=i, context_tokens=i*79, listen=True, end=False, text=""))
            for hop in range(1, 11):
                self.rows.append(dict(seq=(i-1)*10+hop, audio_tokens=1, audio_window_blocks=hop,
                                      unit_closed=hop == 10, sync_media=True, forced_listen=i == 1,
                                      revoked=False, listen=True, end=False, text="", output_tokens=1,
                                      discard="", ahead_ms=100, context_tokens=(i-1+(hop == 10))*79))

    def test_fragment_join_and_independent_eviction(self):
        self.rows[49].update(text="1", listen=False)
        self.rows[59].update(text="2", listen=False, end=True)
        self.reference[4].update(text="12", listen=False, end=True)
        for r in self.reference[100:]:
            r["context_tokens"] -= 1500
        result = compare(self.rows, self.reference)
        self.assertEqual(result["free_steps"], 171)
        self.assertEqual(result["questions"][0]["native"]["text"], "12")
        self.assertEqual(result["differences"]["listen"], [6])
        self.assertEqual(result["reference_drops"], [101])
        self.assertEqual(result["before_first_drop"]["either_text"], 2)
        self.assertEqual(result["before_first_drop"]["exact_fragment"], 0)
        self.assertEqual(result["from_first_drop"]["free"], 72)

    def test_missing_or_unmatched_controls_fail(self):
        with self.assertRaises(ValueError):
            compare(self.rows, self.reference[:-1])
        self.reference[0]["listen"] = False
        with self.assertRaises(ValueError):
            compare(self.rows, self.reference)
