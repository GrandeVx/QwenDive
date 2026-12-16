import base64
import unittest

from lab.audio_check import CASES, evaluate, pause_boundaries, profile, summarize


class AudioChecks(unittest.TestCase):
    def test_queue_and_first_ready(self):
        rows = [dict(at=i*100, ms=10, mel=2, tokens=1) for i in range(1, 361)]
        rows[0]["ms"] = 145
        stats = profile(rows, 100)
        self.assertEqual(stats["over_budget"], 1)
        self.assertEqual(stats["projected_queue_ms"]["p100"], 45)
        self.assertEqual(stats["projected_first_ms"]["p50"], 110)
        self.assertEqual(stats["projected_first_ms"]["p100"], 245)
        rows[0]["tokens"] = 0
        with self.assertRaises(ValueError):
            profile(rows, 100)
        with self.assertRaises(ValueError):
            profile(rows[1:], 100)

    def test_delayed_pool(self):
        rows = [dict(at=i*20, ms=9, mel=1, tokens=int(i % 5 == 0)) for i in range(1, 1801)]
        stats = profile(rows, 20)
        self.assertEqual(stats["projected_first_ms"]["p50"], 109)
        self.assertEqual(stats["projected_all_five_ms"]["p50"], 509)
        rows[0]["tokens"] = 1
        with self.assertRaises(ValueError):
            profile(rows, 20)

    def test_midphrase_pause(self):
        loud = b"\x00\x02"*320
        quiet = bytes(640)
        pcm = loud*3 + quiet*8 + loud*3 + quiet*8
        media = [dict(session=0, turn="first", audio=base64.b64encode(pcm))]
        self.assertEqual(pause_boundaries(media, 100)["exposed_internal_pauses"], [])
        self.assertEqual(pause_boundaries(media, 20)["exposed_internal_pauses"], ["first"])
        self.assertEqual(pause_boundaries(media, 500)["last_release_wait_ms"]["first"], 60)

    def test_media_and_boundaries(self):
        media, rows = [], []
        for mode, cases in CASES:
            if mode != "default":
                continue
            for turn, _, _, targets, _ in cases:
                row = dict(turn=turn, digest=str(len(media)))
                media.append(row)
                rows.append(dict(row, offset=0, text=" ".join(targets), end=bool(targets)))
                rows.append(dict(row, offset=16000, text="", end=False))
        self.assertEqual(evaluate(media, rows)["matches"], len(media))
        rows[-1]["end"] = True
        self.assertEqual(evaluate(media, rows)["matches"], len(media)-1)
        rows[1]["digest"] = "wrong"
        with self.assertRaises(ValueError):
            evaluate(media, rows)
        with self.assertRaises(ValueError):
            summarize([], [])
