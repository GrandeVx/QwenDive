import queue
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop import Session
from realtime.duplex import Activity, TurnGate
from realtime.report import summarize


LOUD = b"\x00\x04"*320
QUIET = bytes(640)


class DuplexTests(unittest.TestCase):
    def test_onset_hysteresis_and_rearming(self):
        activity = Activity()
        self.assertFalse(activity.feed(LOUD*2))
        self.assertFalse(activity.feed(QUIET*2))
        self.assertTrue(activity.feed(LOUD*3))
        self.assertTrue(activity.active)
        self.assertFalse(activity.feed(QUIET*7+LOUD*5))
        self.assertFalse(activity.feed(QUIET*8))
        self.assertFalse(activity.active)
        self.assertTrue(activity.feed(LOUD*3))
        self.assertEqual(activity.revision, 2)
        with self.assertRaises(ValueError):
            activity.feed(b"x")

    def test_voice_interrupts_open_turn_and_one_answer_per_onset(self):
        d = SimpleNamespace(current_turn_ended=True, _streaming_generate_count=4)
        gate = TurnGate()
        self.assertTrue(gate.before(d, QUIET*25)["forced_listen"])
        self.assertTrue(gate.before(d, LOUD*25)["voice"])
        self.assertEqual(d.force_listen_count, 5)
        self.assertFalse(gate.before(d, QUIET*25)["forced_listen"])
        self.assertEqual(d.force_listen_count, 4)
        d.current_turn_ended = False
        gate.after(dict(end=False))
        self.assertFalse(gate.before(d, QUIET*25)["forced_listen"])
        self.assertTrue(gate.before(d, LOUD*25)["interrupted"])
        self.assertTrue(d.current_turn_ended)
        self.assertFalse(gate.before(d, QUIET*25)["forced_listen"])
        gate.after(dict(end=True))
        self.assertTrue(gate.before(d, QUIET*25)["forced_listen"])
        self.assertFalse(gate.before(d, LOUD*4+QUIET*21)["forced_listen"])

    def test_latest_frame_and_no_audio_loss(self):
        s = Session(1, Mock(), "duplex")
        for i in range(25):
            s.frame = bytes([i])
            s.audio(LOUD if i < 3 else QUIET, 16000)
            self.assertEqual(s.onset.is_set(), i >= 2)
        unit = s.units.get_nowait()
        self.assertEqual(unit[2:4], (LOUD*3+QUIET*22, bytes([24])))
        self.assertEqual(unit[-1], 1)
        with self.assertRaises(queue.Empty):
            s.units.get_nowait()

    def test_older_inflight_caption_is_dropped_on_voice(self):
        s = Session(1, Mock(), "duplex")
        s.frame = b"frame"
        s.audio(QUIET*25, 16000)
        def infer(*_):
            s.audio(LOUD*3, 16000)
            return dict(seq=1, held=False, listen=False, audio_tokens=5, image_tokens=64,
                        prefill_ms=20, decode_ms=5, text="stale", end=False)
        s.send.side_effect = lambda **_: s.stop()
        with patch("builtins.print"):
            s.consume(SimpleNamespace(push=infer, block_ms=500))
        self.assertIsNone(s.fault)
        self.assertTrue(s.send.call_args.kwargs["stale"])
        self.assertNotIn("caption", s.send.call_args.kwargs)

    def test_cadence_aware_queue(self):
        rows = [dict(session=1, seq=i, held=False, ms=600, block_ms=500, text="",
                     prefill_ms=300, decode_ms=300) for i in [1,2]]
        summary = summarize(rows)
        self.assertEqual(summary["projected_queue_ms"]["p100"], 100)
        self.assertEqual(summary["over_budget"], 2)
        rows[1]["block_ms"] = 1000
        with self.assertRaises(ValueError):
            summarize(rows)

    def test_synthetic_replay_preserves_all_samples(self):
        import base64
        import hashlib
        import io
        from lab.cadence_check import replay
        pcm = bytes(range(256))*125
        packet = dict(profile="default", session=0, turn="quiet",
                      audio=base64.b64encode(pcm), image=base64.b64encode(b"png"),
                      digest=hashlib.sha256(pcm+b"png").hexdigest())
        for period in (1000, 500, 200):
            link = Mock(block_ms=period, rate=16000)
            link.push.side_effect = lambda *_: {}
            replay(link, "duplex", [packet], io.StringIO())
            samples = [call.args[0] for call in link.push.call_args_list]
            self.assertEqual(len(samples), 1000//period)
            self.assertEqual(b"".join(samples), pcm)
            with self.assertRaises(ValueError):
                replay(link, "duplex", [dict(packet, digest="bad")], io.StringIO())
