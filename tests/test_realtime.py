import base64
import queue
import socket
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from desktop import Turns, Session
from realtime.link import Link
from realtime.service import session, Pacing


class Stub:
    info = dict(rate=16000, image="png", audio="pcm16le", model="test", block_ms=1000, stage_image=True,
                profile_ms={"duplex": 500, "duplex-200": 200})
    active = False

    def reset(self, profile):
        self.active = True

    def stage(self, image):
        self.prepared = image

    def step(self, audio, image):
        return dict(text=image, listen=False, end=True)


class RuntimeTests(unittest.TestCase):
    def pair(self):
        server, client = socket.socketpair()
        def run():
            with server:
                try:
                    session(Stub(), server)
                except ValueError:
                    pass
        threading.Thread(target=run, daemon=True).start()
        self.addCleanup(client.close)
        proc = SimpleNamespace(stdout=client.makefile("rb"), stdin=client.makefile("wb"))
        self.addCleanup(proc.stdout.close)
        self.addCleanup(proc.stdin.close)
        return Link(proc)

    def test_isolated_sessions_and_image_reuse(self):
        link = self.pair()
        link.start()
        self.assertEqual(link.push(bytes(32000), b"a")["text"], "YQ==")
        self.assertEqual(link.push(bytes(32000), b"a")["text"], "YQ==")
        self.assertEqual(link.push(bytes(32000), b"b")["text"], "Yg==")
        link.start()
        self.assertIsNone(link.previous)
        self.assertEqual(link.push(bytes(32000), b"b")["seq"], 1)
        self.assertNotEqual(link.sid, self.pair().sid)

    def test_missing_frame_after_reset_and_sequence_gap_fail(self):
        for seq in (1, 3):
            link = self.pair()
            link.start()
            link.push(bytes(32000), b"a")
            link.start()
            link.send("unit", seq=seq, audio="YQ==", image=None if seq == 1 else "YQ==")
            with self.assertRaises(ConnectionError):
                link.receive("result", 1)

    def test_negotiate_period_reset_and_holds(self):
        link = self.pair()
        for profile, period in (("duplex",500), ("duplex-200",200), ("default",1000)):
            link.start(profile)
            self.assertEqual(link.block_ms, period)
            packet = bytes(period*32)
            for _ in range(2000//period):
                self.assertFalse(link.push(packet, b"frame")["held"])
            self.assertTrue(link.push(packet, b"frame")["held"])
            with self.assertRaises(ValueError):
                link.push(packet*2, b"frame")
        link.info.pop("profile_ms")
        with self.assertRaises(RuntimeError):
            link.start("duplex")

    def test_short_audio_rejected(self):
        link = self.pair()
        with self.assertRaises(ValueError):
            link.push(b"", b"png")

    def test_notes_only_on_completed_response(self):
        t = Turns()
        self.assertNotIn("note", t.update(dict(text="NOTE|Hello", end=False)))
        self.assertEqual(t.update(dict(text=" world", end=True))["note"], "Hello world")
        self.assertNotIn("erase", t.update(dict(text="Do not ERASE", end=True)))
        self.assertTrue(t.update(dict(text="ERASE", end=True))["erase"])
        self.assertEqual(t.update(dict(text="C 123 456", end=True)), {"caption":"C 123 456"})

    def test_frame_is_paired_at_end_of_block_and_backlog_is_bounded(self):
        s = Session(1, Mock())
        s.frame = b"old"
        s.audio(b"ab",4)
        s.frame = b"new"
        s.audio(b"cd",4)
        s.frame = b"later"
        self.assertEqual(s.units.get()[2:4], (b"abcd",b"new"))
        s.audio(b"ab",4)
        s.epoch += 1
        s.audio(b"cd",4)
        self.assertTrue(s.units.empty())
        for _ in range(5):
            s.audio(b"abcd",4)
        with self.assertRaises(queue.Full):
            s.audio(b"abcd",4)

    def test_stop_during_inference_discards_late_note(self):
        s = Session(1, Mock())
        s.frame = b"x"
        s.audio(b"ab",2)
        link = Mock()
        link.push.side_effect = lambda *_: s.stop()
        s.consume(link)
        s.send.assert_not_called()
        self.assertIsNone(s.fault)

    def test_reset_drops_queued_units_and_splits_responses(self):
        s = Session(1, Mock(), "notes")
        s.frame = b"x"
        s.audio(b"ab",2)
        s.epoch += 1
        s.audio(b"cd",2)
        link = Mock()
        link.push.return_value = dict(seq=1, held=False, listen=False, audio_tokens=10, image_tokens=64,
                                     prefill_ms=20, decode_ms=5, text="NOTE|Hi", end=True)
        s.send.side_effect = lambda **_: s.stop()
        with patch("builtins.print") as log:
            s.consume(link)
        link.start.assert_called_once_with("notes", adaptive=True)
        link.push.assert_called_once_with(b"cd", b"x")
        self.assertEqual(s.send.call_args.kwargs["note"], "Hi")
        self.assertNotIn("Hi", log.call_args.args[0])


    def test_idle_heartbeats_do_not_hide_a_new_image_or_audio(self):
        link = self.pair()
        link.start()
        self.assertEqual([link.push(bytes(32000), b"x")["held"] for _ in range(4)],
                         [False, False, True, True])
        self.assertFalse(link.push(bytes(32000), b"y")["held"])
        self.assertFalse(link.push(b"\x00\x08"*16000, b"y")["held"])
        self.assertFalse(link.push(bytes(32000), b"y")["held"])
        link.start(adaptive=False)
        self.assertFalse(any(link.push(bytes(32000), b"y")["held"] for _ in range(5)))

    def test_open_response_keeps_advancing(self):
        pacing = Pacing(Stub.info, True)
        silence = base64.b64encode(bytes(32000))
        pacing.generating = True
        self.assertFalse(any(pacing.hold(silence, False) for _ in range(6)))
        pacing.generating = False
        self.assertTrue(pacing.hold(silence, False))
        with self.assertRaises(ValueError):
            pacing.hold("", False)

    def test_preview_commit_miss_and_reset(self):
        link = self.pair()
        link.start()
        self.assertTrue(link.stage(b"a"))
        self.assertEqual(link.seq, 0)
        self.assertTrue(link.push(bytes(32000), b"a")["staged"])
        self.assertFalse(link.stage(b"a"))
        self.assertTrue(link.stage(b"b"))
        self.assertFalse(link.stage(b"c"))
        result = link.push(bytes(32000), b"c")
        self.assertFalse(result["staged"])
        self.assertEqual(result["text"], "Yw==")
        self.assertTrue(link.stage(b"b"))
        self.assertTrue(link.push(bytes(32000), b"c")["held"])
        self.assertTrue(link.stage(b"d"))
        link.start()
        self.assertIsNone(link.staged)
        link.send("unit", seq=1, staged=True, audio="YQ==", image=None)
        with self.assertRaises(ConnectionError):
            link.receive("result", 1)

    def test_preview_never_masks_a_visual_change(self):
        link = self.pair()
        link.start()
        for _ in range(3):
            link.push(bytes(32000), b"old")
        self.assertTrue(link.stage(b"new"))
        reply = link.push(bytes(32000), b"new")
        self.assertFalse(reply["held"])
        self.assertEqual(reply["text"], "bmV3")

    def test_early_video_keeps_latest_frame_and_complete_audio(self):
        s = Session(1, Mock(), "fp8-stage")
        s.frame = b"old"
        for _ in range(7):
            s.audio(b"ab",20)
        self.assertEqual(s.units.get()[2:4], (None, b"old"))
        s.frame = b"new"
        for _ in range(3):
            s.audio(b"cd",20)
        self.assertEqual(s.units.get()[2:4], (b"ab"*7+b"cd"*3, b"new"))
