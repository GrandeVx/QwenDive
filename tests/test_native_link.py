import io
import struct
import unittest
from types import SimpleNamespace

from realtime.link import NativeLink


class NativeProtocol(unittest.TestCase):
    def link(self):
        class Fixture(NativeLink):
            def receive(self, event, timeout):
                return {"session": 1, "version": 1, "audio": "pcm16le", "image": "png",
                        "rate": 16000, "block_ms": 100, "profile_ms": {"live": 100, "studio": 100}}
        return Fixture(SimpleNamespace(stdin=io.BytesIO()))

    def test_packets(self):
        link = self.link()
        link.start("studio")
        for _ in range(2):
            self.assertEqual(link.video(b"image"), 1)
        for i in range(5):
            self.assertEqual(link.sample(bytes(640)), i == 4)
        expected = struct.pack("<III", 1, 1, 0) + struct.pack("<III", 2, 1, 5) + b"image"
        for i in range(5):
            expected += struct.pack("<III", 3, i+1, 640) + bytes(640)
        self.assertEqual(link.process.stdin.getvalue(), expected)
        self.assertEqual(list(link.pending), [(1, 1)])
        with self.assertRaises(RuntimeError):
            link.start("live")

    def test_no_implicit_fallback(self):
        link = self.link()
        with self.assertRaises(ValueError):
            link.start("default")
        self.assertEqual(link.process.stdin.getvalue(), b"")
        link.start("live")
        self.assertEqual(link.process.stdin.getvalue(), struct.pack("<III", 1, 0, 0))
        with self.assertRaises(ValueError):
            link.sample(bytes(640))

    def test_preview_keeps_request_in_flight(self):
        link = self.link()
        link.pending.append((1, 2))
        packets = iter([dict(seq=1, frame=2, partial=True, text="Lily"),
                        dict(seq=1, frame=2, partial=True, text="Lily Adams"),
                        dict(seq=1, frame=2, text="Lily Adams", end=False)])
        link.receive = lambda *_: next(packets)
        self.assertEqual(link.read_update()["text"], "Lily")
        self.assertEqual(list(link.pending), [(1, 2)])
        self.assertFalse(link.result()["end"])
        self.assertFalse(link.pending)

    def test_native_observation_profiles(self):
        from realtime.link import OBSERVATION
        link = self.link()
        with self.assertRaises(RuntimeError):
            link.start("responsive")
        for code, name in enumerate(OBSERVATION, 2):
            link.info["profile_ms"][name] = 100
            link.start(name)
            self.assertTrue(link.progressive)
            self.assertEqual(link.process.stdin.getvalue()[-12:], struct.pack("<III", 1, code, 0))

    def test_provisional_caption_never_moves_pointer(self):
        from desktop import Turns
        turns = Turns(True)
        for part in ("P", "Poi", "POINT|1|2", "|1|2"):
            self.assertIsNone(turns.preview(part))
        self.assertEqual(turns.preview("Hello"), "Hello")
        self.assertEqual(turns.text, "")
        self.assertEqual(turns.update(dict(text="POINT|1|2", end=True, committed_frame=2)), {"point":[1,2]})

    def test_changed_frames_survive_backlog(self):
        from desktop import Session
        from unittest.mock import Mock
        session = Session(1, Mock(), "responsive")
        link = Mock(index=0)
        seen = []
        link.video.side_effect = lambda frame: seen.append(frame)
        link.sample.side_effect = lambda _: True
        link.available.side_effect = lambda: len(seen) == 4
        link.read_update.side_effect = [dict(partial=True), dict(partial=False)]
        for i in range(4):
            session.frame = bytes([i])
            session.audio(bytes(640), 640)
        replies = session.responses(link)
        self.assertTrue(next(replies)[-1]["partial"])
        self.assertEqual(session.inflight, 4)
        self.assertFalse(next(replies)[-1]["partial"])
        self.assertEqual(session.inflight, 3)
        self.assertEqual(seen, [bytes([i]) for i in range(4)])
        session.stop()

    def test_dialogue_recovery_after_two_equal_answers(self):
        from lab.native_dialogue import check
        rows = [dict(seq=i, voice=not text, text=text, end=bool(text),
                     duplicate=i==4, recovered=i==5) for i, text in
                enumerate(("", "742", "", "742", "", "12 videos.", "", "Ocean Studio."), 1)]
        check(rows)
        for index, change in [(1, dict(voice=True)), (3, dict(duplicate=False)),
                              (4, dict(recovered=False)), (5, dict(text="742"))]:
            with self.assertRaises(ValueError):
                check([dict(r, **change) if i == index else r for i, r in enumerate(rows)])

    def test_control_requires_native_profile_and_serializable_fresh_proposal(self):
        import hashlib
        import json
        from unittest.mock import Mock, patch
        from desktop import Session
        link = self.link()
        with self.assertRaises(RuntimeError):
            link.start("actions")
        link.info["profile_ms"]["actions"] = 100
        link.start("actions")
        self.assertEqual(link.process.stdin.getvalue(), struct.pack("<III", 1, 6, 0))
        link.previous = hashlib.sha256(b"current").digest()
        link.frame = 1
        for image, text, expected in [(b"current", "CLICK|200|300", "CLICK|200|300"),
                                      (b"current", "WRITE|7|9|Rome", "WRITE|7|9|Rome"),
                                      (b"current", "NOTE|test", None),
                                      (b"current", "CLICK|1|1200", None),
                                      (b"changed", "CLICK|200|300", None)]:
            send = Mock()
            session = Session(1, send, "actions")
            session.frame = image
            reply = dict(seq=1, text=text, end=True, committed_frame=1, held=False,
                         listen=False, audio_tokens=1, image_tokens=64, prefill_ms=0, decode_ms=0)
            session.responses = lambda _: iter([(0, 0, 0, 0, 0, 0, reply)])
            with patch("builtins.print") as log:
                session.consume(link)
            self.assertFalse(session.fault)
            update = send.call_args.kwargs
            json.dumps(update)
            self.assertEqual(update.get("proposal"), expected)
            self.assertNotIn("action", update)
            self.assertNotIn(text, log.call_args.args[0])
            if expected:
                self.assertEqual(update["image_id"], link.previous.hex())

    def test_synchronized_feedback_follows_media_and_accepts_late_answers(self):
        from desktop import DialogueFeedback
        feedback = DialogueFeedback()

        def feed(seq, phase="idle", visible=False, end=False):
            return feedback.update(dict(seq=seq, voice=phase=="voice", phase=phase, end=end), visible)

        self.assertEqual(feed(10, "voice"), "voice")
        self.assertEqual(feed(39, end=True), "waiting")  # empty terminator
        self.assertEqual(feed(40), "silent")
        self.assertEqual(feed(41, "answer", True), "answer")
        self.assertEqual(feed(71, "stalled"), "stalled")
        self.assertEqual(feed(72), "stalled")
        self.assertEqual(feed(73, visible=True, end=True), "idle")
        self.assertEqual(feed(105), "idle")

    def test_synchronized_dialogue_is_read_only_and_ignores_startup_output(self):
        from desktop import Session
        from unittest.mock import Mock, patch
        import hashlib
        link = self.link()
        link.frame = 1
        link.previous = hashlib.sha256(b"image").digest()

        def replay(session):
            for i, (rev, text) in enumerate([(0, "Guess"), (0, "CLICK|1|2"), (1, "Hello"),
                                             (1, "CLICK|1|2"), (1, "WRITE|7|9|Rome"),
                                             (1, "POINT|7|9"), (1, "NOTE|test"), (1, "ERASE")], 1):
                session.activity.revision = rev
                yield (0, 0, 0, 0, rev, 0, dict(seq=i, text=text, end=True, committed_frame=1,
                       held=False, listen=False, audio_tokens=1, image_tokens=64, prefill_ms=0,
                       decode_ms=0, sync_media=True, phase="idle", voice=False))

        for mode in ("actions", "dialogue", "dialogue-1s"):
            send = Mock()
            session = Session(1, send, mode)
            session.frame = b"image"
            session.responses = lambda _: replay(session)
            with patch("builtins.print"):
                session.consume(link)
            self.assertFalse(session.fault)
            rows = [call.kwargs for call in send.call_args_list]
            self.assertEqual(len(rows), 8)
            self.assertEqual(rows[1]["decision_ms"], 1000 if mode == "dialogue-1s" else 500)
            self.assertEqual([r["caption"] for r in rows if "caption" in r], ["Hello"])
            self.assertNotIn("proposal", rows[1])
            if mode == "actions":
                self.assertEqual(rows[3]["proposal"], "CLICK|1|2")
            else:
                for r in rows:
                    self.assertFalse({"action", "proposal", "point", "note", "erase"} & r.keys())
