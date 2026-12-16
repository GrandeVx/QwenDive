import base64
import unittest

from lab.native_report import matched_decode, motion


class NativeReportTests(unittest.TestCase):
    def setUp(self):
        silent = bytes(32000)
        voiced = b"\x00\x04"*16000
        turns = ["quiet"]*4 + ["first"]*7 + ["followup"]*5
        self.media = [dict(turn=name, audio=base64.b64encode(voiced if n in (4,11) else silent))
                      for n, name in enumerate(turns)]
        self.rows = [dict(seq=i, frame=(i+1)//2, committed_frame=(i+1)//2, audio_tokens=1,
                          unit_closed=i%5==0, arrival_ms=100*i+45, decode_ms=20,
                          text={55:"Lily Adams", 125:"Nora Scott"}.get(i, ""), end=i in (55,125))
                     for i in range(1,161)]
        self.trace = dict(rows=self.rows, native_calls=36, max_input_lag_ms=1)

    def test_motion_marks_missing_turn_and_response_delay(self):
        result = motion(self.media, self.trace)
        self.assertEqual(result["observations"], 32)
        self.assertEqual(result["turns"]["first"]["first_text_ms"], 545)
        self.assertTrue(all(t["match"] for t in result["turns"].values()))
        self.rows[54]["text"] = ""
        first = motion(self.media, self.trace)["turns"]["first"]
        self.assertIsNone(first["first_text_ms"])
        self.assertFalse(first["match"])

    def test_motion_rejects_stale_frames_and_missing_packets(self):
        self.rows[4]["committed_frame"] = 1
        with self.assertRaisesRegex(ValueError, "frame"):
            motion(self.media, self.trace)
        self.rows.pop()
        with self.assertRaisesRegex(ValueError, "reordered"):
            motion(self.media, self.trace)

    def test_matched_decode_excludes_different_work_and_silence(self):
        item = dict(digest="abc", text="name", listen=False, end=True,
                    output_tokens=3, forwards=4, decode_ms=100)
        changed = [dict(item, **diff) for diff in (dict(forwards=5), dict(text=""),
                   dict(end=False), dict(output_tokens=1), dict(digest="other"), dict(decode_ms=70))]
        score = matched_decode([item]*len(changed), changed)
        self.assertEqual(score["packets"], 1)
        self.assertEqual(score["candidate_ms"]["p50"], 70)

    def test_intermediate_frame_and_early_decision(self):
        self.trace["profile"] = "responsive"
        last = 0
        for row in self.rows:
            if row["seq"] == 53:
                row.update(unit_closed=True, release=True)
            if row["unit_closed"]:
                row["observed_frames"] = list(range(last+1, row["frame"]+1))
                last = row["frame"]
        self.rows[51].update(first_preview_ms=5020, revoked=True)
        self.rows[54]["first_preview_ms"] = 5350
        report = motion(self.media, self.trace)
        self.assertEqual(report["observations"], 80)
        self.assertEqual(report["turns"]["first"]["preview_ms"], 350)
        self.rows[4]["observed_frames"].pop(1)
        with self.assertRaisesRegex(ValueError, "intermediate"):
            motion(self.media, self.trace)
