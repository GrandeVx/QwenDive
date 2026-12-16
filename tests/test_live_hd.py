import base64
import hashlib
import queue
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import desktop
from realtime import duplex
from realtime.pipeline import Lane
from realtime.venus_fast import PointFormat


class LiveTests(unittest.TestCase):
    def setUp(self):
        self.gate = duplex.TurnGate()
        self.watch = duplex.TurnWatch()
        self.d = SimpleNamespace(current_turn_ended=True, _streaming_generate_count=0)
        self.voice = b"\0\x04"*1600

    def step(self, pcm=bytes(3200), text="", end=False):
        flags = self.gate.before(self.d, pcm)
        retry = self.watch.before(self.gate, flags, True)
        reply = dict(text=text, end=end)
        self.watch.after(self.gate, self.d, reply, flags, True)
        self.gate.after(reply)
        return retry, reply["phase"]

    def test_idle_noise_and_silence_do_not_force_speech(self):
        for _ in range(10):
            self.assertEqual(self.step(), (False, "idle"))
        self.step(self.voice)
        self.assertFalse(any(self.step()[0] for _ in range(9)))
        self.assertFalse(self.gate.pending)

    def test_retry_once_then_rearm_after_silence(self):
        self.step(self.voice)
        self.step(self.voice)
        self.step()
        steps = [self.step() for _ in range(12)]
        self.assertEqual([i for i,(retry,_) in enumerate(steps) if retry], [3])
        self.assertEqual(steps[-1], (False, "silent"))
        self.assertFalse(self.gate.pending)
        self.assertEqual(self.step(self.voice), (False, "voice"))
        self.step()
        self.assertEqual(self.step(text="Hello", end=True), (False, "idle"))

    def test_empty_end_can_recover_and_empty_decode_releases_turn(self):
        self.step(self.voice)
        self.step(self.voice)
        self.step()
        self.step(end=True)
        self.assertTrue(self.gate.pending)
        self.assertEqual(self.step(text="Hello"), (False, "answer"))
        self.d.current_turn_ended = False
        self.step()
        self.assertEqual(self.step(), (False, "stalled"))
        self.assertTrue(self.d.current_turn_ended)
        self.assertFalse(self.gate.pending)

    def test_turn_limit_resets_on_new_speech(self):
        self.step(self.voice)
        self.step()
        for _ in range(24):
            last = self.step(text="more")
        self.assertEqual(last[1], "stalled")
        self.step(self.voice)
        self.assertEqual(self.watch.decisions, 0)

    def test_pointer_requires_completed_fresh_response(self):
        for final, frame, expected in [("000", 1, {"point":[42,1000]}), ("001", 1, {"point_missing":True}),
                                       ("000", 2, {"point_missing":True})]:
            turns = desktop.Turns(True)
            for part in ["Po","int","|42|1"]:
                self.assertEqual(turns.update(dict(text=part, end=False, committed_frame=1)), {})
            self.assertEqual(turns.update(dict(text=final, end=True, committed_frame=frame)), expected)
        for value in ["POINT|1|1|", "POINT|-1|10", "POINT|1e2|50", "POINT|3|9 more", "POINT|٠|4"]:
            self.assertIsNone(desktop.point(value))
        self.assertEqual(desktop.Turns().update(dict(text="POINT|0|0", end=True)), {"caption":"POINT|0|0"})

    def test_short_pointer_and_caption_boundaries(self):
        for text, expected in [("|507|412", {"point":[507,412]}),
                               ("|507|412 more", {"point_missing":True}),
                               ("Answer<think>", {"caption":"Answer"}),
                               ("See |507|412", {"caption":"See |507|412"})]:
            self.assertEqual(desktop.Turns(True).update(dict(text=text, end=True, committed_frame=2)), expected)

    def test_stale_screen_at_dispatch(self):
        for frame, expected in [(b"new","point_missing"),(b"same","point")]:
            session = desktop.Session(1, Mock(), "live")
            session.frame = frame
            reply = dict(seq=1, held=False, listen=False, audio_tokens=1, image_tokens=64, prefill_ms=0,
                         decode_ms=0, text="POINT|100|100", end=True, committed_frame=1)
            session.responses = lambda _: [(0, 0, 0, 0, 0, 0, reply)]
            with patch("builtins.print") as log:
                session.consume(SimpleNamespace(block_ms=100, frame=1, previous=hashlib.sha256(b"same").digest()))
            self.assertIsNone(session.fault)
            self.assertIn(expected, session.send.call_args.kwargs)
            self.assertNotIn("POINT", str(log.call_args))
            stats = session.send.call_args.kwargs
            self.assertEqual(stats["point_sent"], expected == "point")
            self.assertEqual(stats["point_rejected"], expected == "point_missing")
            self.assertNotIn("[100, 100]", str(log.call_args))

    def test_format_only_after_marker(self):
        tokenizer = SimpleNamespace(convert_tokens_to_ids=ord)
        fmt = PointFormat(SimpleNamespace(tokenizer=tokenizer, turn_eos_token_id=1, chunk_eos_token_id=2))
        for fmt.body in ["", "POINT", None]:
            self.assertIsNone(fmt.choices())
        fmt.body = "POINT|"
        self.assertEqual(fmt.choices(), list(map(ord,"0123456789")))
        fmt.body = "POINT|100"
        self.assertEqual(fmt.choices(), [ord("|"),ord("0")])
        fmt.body = "POINT|1000|0"
        self.assertEqual(fmt.choices(), [1])
        fmt.body = "POINT|12|999"
        self.assertEqual(fmt.choices(), [1])

    def test_static_frame_gets_one_detail_pass_per_turn(self):
        calls, errors, rows = [], [], queue.Queue()
        def video(image, slices=1):
            calls.append((image, slices))
            return image
        backend = SimpleNamespace(live=True, video=video, observe=lambda _:0, audio=lambda x:x,
                                  respond=lambda *a,**kw:{})
        with patch.dict("sys.modules", duplex=duplex):
            lane = Lane(backend, lambda **r:rows.put(r), errors.append,
                        progressive=True, preempt=True, visual=True)
        self.addCleanup(lane.close)
        lane.submit(dict(op="video", frame=1, image="same"))
        for n in range(100):
            pcm = self.voice[:640] if n < 12 or 50 <= n < 62 else bytes(640)
            lane.submit(dict(op="sample", frame=1, index=n+1, audio=base64.b64encode(pcm)))
        for _ in range(20):
            rows.get(timeout=2)
        self.assertFalse(errors)
        self.assertEqual(calls, [("same",1),("same",4),("same",4)])
