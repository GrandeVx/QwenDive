import base64
import queue
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from realtime import duplex
from realtime.pipeline import Lane
from realtime.venus_fast import Decoder, interruptible_generate


class FlowTests(unittest.TestCase):
    def lane(self, backend):
        self.rows, self.errors = queue.Queue(), queue.Queue()
        with patch.dict("sys.modules", duplex=duplex):
            lane = Lane(backend, lambda **r:self.rows.put(r), self.errors.put,
                        progressive=True, preempt=True, visual=True)
        self.addCleanup(lane.close)
        self.n = 0
        return lane

    def samples(self, lane, n, loud=False):
        for _ in range(n):
            self.n += 1
            pcm = b"\x00\x04"*320 if loud else bytes(640)
            lane.submit(dict(op="sample", frame=lane.frame_id, index=self.n,
                             audio=base64.b64encode(pcm)))

    def test_transient_frame_and_speech_gate(self):
        """One second of input time through the live scheduler, without a GPU."""
        frames = []
        unit, gate = duplex.AudioUnit(), duplex.TurnGate()
        model = SimpleNamespace(current_turn_ended=True, _streaming_generate_count=0)

        def respond(raw, defer, cancelled):
            close, flags = unit.advance(gate, model, raw)
            return dict(boundary=close, **flags)

        lane = self.lane(SimpleNamespace(
            live=True, video=lambda image, slices=1: image, audio=base64.b64decode,
            observe=lambda image: frames.append(image) or 0, respond=respond))
        # A banner visible from 200 to 400 ms vanishes before the first commit.
        for frame, image, packets in [(1, "page", 10), (2, "banner", 10), (3, "page", 5)]:
            lane.submit(dict(op="video", frame=frame, image=image))
            self.samples(lane, packets, loud=True)
        self.samples(lane, 25)
        rows = [self.rows.get(timeout=2) for _ in range(10)]
        self.assertEqual([r["seq"] for r in rows], list(range(1, 11)))
        self.assertEqual([(r["seq"], r["committed_frame"], r["forced_listen"])
                          for r in rows if r["boundary"]], [(5, 3, True), (10, 3, False)])
        self.assertEqual(frames, ["page", "page"])  # Same frame, then detail after release.
        self.assertTrue(self.errors.empty())

    def test_video_can_lag_until_fifth_token_and_cannot_leak_forward(self):
        release = threading.Event()
        frames = []
        def video(x):
            release.wait(3)
            return x
        backend = SimpleNamespace(video=video, observe=lambda x:frames.append(x) or 0,
                                  audio=lambda x:x, respond=lambda _,defer,cancelled:dict(defer=defer))
        lane = self.lane(backend)
        self.addCleanup(release.set)
        lane.submit(dict(op="video", frame=1, image="one"))
        self.samples(lane, 20)
        for _ in range(4):
            self.assertTrue(self.rows.get(timeout=1)["defer"])
        lane.submit(dict(op="video", frame=2, image="two"))
        self.samples(lane, 5)
        lane.submit(dict(op="video", frame=3, image="three"))
        self.samples(lane, 25)
        release.set()
        self.assertEqual(self.rows.get(timeout=2)["frame"], 2)
        for _ in range(5):
            self.assertEqual(self.rows.get(timeout=2)["frame"], 3)
        self.assertEqual(frames, ["two","three"])
        self.assertTrue(self.errors.empty())

    def test_reader_cancels_while_writer_is_busy(self):
        active, release = threading.Event(), threading.Event()
        def respond(_,defer,cancelled):
            active.set()
            release.wait(2)
            return dict(cancelled=cancelled() is not None)
        lane = self.lane(SimpleNamespace(audio=lambda x:x, video=lambda x:x, respond=respond))
        self.addCleanup(release.set)
        lane.submit(dict(op="video", frame=1, image="one"))
        self.samples(lane, 5)
        self.assertTrue(active.wait(1))
        self.samples(lane, 3, True)
        release.set()
        self.assertTrue(self.rows.get(timeout=1)["cancelled"])
        self.samples(lane, 2, True)
        self.assertFalse(self.rows.get(timeout=1)["cancelled"])

    def test_cancellation_after_sampling_ignores_the_sample(self):
        native = Mock()
        decoder = Decoder(native, [77])
        decoder.cancelled = Mock(side_effect=[None, time.monotonic()])
        from realtime.venus_fast import Revoked
        with self.assertRaises(Revoked):
            decoder.decode(logits=None)
        native.decode.assert_called_once()

    def test_correction_input_starts_with_a_confirmed_onset(self):
        from lab.interrupt_check import inputs
        loud = b"\x00\x04"*320
        data = [dict(turn="correction", audio=base64.b64encode(bytes(640)+loud*3))]
        _, correction = inputs(data)
        self.assertEqual(len(correction), 3200)
        self.assertTrue(duplex.Activity().feed(correction[:1920]))

    def test_cancel_rewinds_only_unpublished_decode(self):
        native = Mock(generated_tokens=[5], generated_special_tokens=[], context="old")
        decoder = Decoder(native, [77])
        decoder.forwards = 1
        native._window_enabled = False
        state = [1,2,3]
        native.get_cache_length.side_effect = lambda:len(state)
        decoder.kv = Mock()
        decoder.kv.commit.side_effect = lambda n:state.__delitem__(slice(n,None))
        decoder.kv.feed.side_effect = lambda seq, _:state.extend(seq)
        d = SimpleNamespace(decoder=decoder, res_ids=[6], speak_count=1, total_ids=[], total_hidden=[])
        def generate(**kwargs):
            native.generated_tokens.append(7)
            native.generated_special_tokens.append(8)
            native.context += "extra"
            d.res_ids.append(9)
            d.speak_count += 1
            state.extend([7,8])
            decoder.decode(logits=None)
        d.streaming_generate = generate
        result = interruptible_generate(d, time.monotonic, [40,41])
        self.assertEqual(result["revoked"], 2)
        self.assertEqual(state, [1,2,3,40,41])
        self.assertEqual((native.generated_tokens, native.generated_special_tokens, native.context),
                         ([5], [], "old"))
        self.assertEqual((d.res_ids, d.speak_count), ([6],1))
        self.assertIsNone(decoder.cancelled)
        native.register_unit_end.assert_called_once()
        decoder.decode(logits=None)
        native.decode.assert_called_once()
