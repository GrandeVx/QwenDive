import os
import unittest
from unittest.mock import patch

from native.diagnostics.sync import schedule, summarize
from realtime.link import connect


class SyncTests(unittest.TestCase):
    def rows(self):
        return [dict(seq=i, audio_tokens=1, audio_window_blocks=i, unit_closed=i==5,
                     sync_media=True, forced_listen=False, revoked=False, listen=False,
                     discard="", output_tokens=4, text="word", end=True, ahead_ms=100,
                     context_tokens=121 if i<5 else 198, arrival_ms=100*i+150)
                for i in range(1, 6)]

    def test_jitter_does_not_change_the_media_clock(self):
        times = list(schedule(100, [{"start": 2}], "delayed"))
        self.assertEqual(len(times), 100)
        self.assertEqual(times[74:89], [1500]+[1760]*13+[1780])
        self.assertEqual(times[-1], 2000)
        self.assertEqual(list(schedule(3, [], "paced")), [20, 40, 60])

    def test_commit_requires_audio_and_exact_context_growth(self):
        rows = self.rows()
        self.assertEqual(summarize(rows, True)["output"], {1: "word"})
        for key, value in (("ahead_ms", 80), ("context_tokens", 201), ("seq", 7),
                           ("sync_media", False), ("discard", "voice")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize(rows[:-1]+[dict(rows[-1], **{key: value})], True)

    def test_rollback_cannot_leave_an_action_or_an_end_token(self):
        rows = self.rows()
        rows[-1].update(revoked=True, text="", end=False, listen=True, ahead_ms=60,
                        output_tokens=0, context_tokens=195, discard="voice")
        self.assertEqual(summarize(rows, True)["revoked"], [1])
        for key, value in (("text", "POINT|1|1"), ("end", True), ("listen", False),
                           ("output_tokens", 1), ("context_tokens", 196)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize(rows[:-1]+[dict(rows[-1], **{key: value})], True)

    def test_explicit_worker_route(self):
        with patch.dict(os.environ, QWENDIVE_NATIVE="1", QWENDIVE_SYNC="1", QWENDIVE_REVISE="1"), \
                patch("realtime.link.subprocess.Popen") as popen, patch("realtime.link.NativeLink"):
            with connect():
                self.assertEqual(popen.call_args.args[0][-1], "bash qwendive-native/sync/run.sh")
            with connect(dialogue_ms=500):
                self.assertEqual(popen.call_args.args[0][-1], "bash qwendive-native/dialogue/run.sh")
            with connect(dialogue_ms=1000):
                self.assertEqual(popen.call_args.args[0][-1], "bash qwendive-native/dialogue-1s/run.sh")

    def test_second_combines_ten_revision_hops_with_latest_frame(self):
        rows = [dict(self.rows()[0], seq=i, audio_window_blocks=i, unit_closed=False,
                     context_tokens=8, arrival_ms=100*i+150) for i in range(1, 11)]
        rows[-1].update(unit_closed=True, observed_frames=[7], context_tokens=90)
        result = summarize(rows, True, 10)
        self.assertEqual(result["decisions"], 1)
        self.assertEqual(result["output"], {1: "word"})
        for key, value in (("audio_window_blocks", 5), ("observed_frames", [6, 7]),
                           ("context_tokens", 89), ("ahead_ms", 99)):
            with self.subTest(key=key), self.assertRaises(ValueError):
                summarize(rows[:-1]+[dict(rows[-1], **{key: value})], True, 10)
        rows[4]["unit_closed"] = True
        with self.assertRaises(ValueError):
            summarize(rows, True, 10)
