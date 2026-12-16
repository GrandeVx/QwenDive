import os
import threading
import unittest
from queue import Queue
from types import SimpleNamespace
from unittest.mock import Mock

from realtime.pipeline import Lane
from realtime.link import Link


class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.release = threading.Event()
        self.rows = Queue()
        self.aborted = Queue()
        self.history = []
        self.backend = SimpleNamespace(
            image_tokens=64, video=lambda x: x, audio=lambda x: x,
            observe=lambda x: self.history.append(x) or 1,
            respond=lambda x: self.history.append(x) or {"text": x})
        self.lane = Lane(self.backend, lambda **r: self.rows.put(r), self.aborted.put)
        self.addCleanup(self.lane.close)
        self.addCleanup(self.release.set)

    def video(self, n):
        self.lane.submit(dict(op="video", frame=n, image=f"v{n}"))

    def audio(self, n, frame):
        self.lane.submit(dict(op="audio", frame=frame, seq=n, audio=f"a{n}"))

    def test_audio_progresses_while_image_is_blocked(self):
        def blocked(x):
            self.release.wait(3)
            return x
        done = threading.Event()
        self.backend.video = blocked
        self.backend.audio = lambda x: done.set() or x
        self.video(1)
        self.audio(1, 1)
        self.assertTrue(done.wait(1))
        self.assertEqual(self.history, [])
        self.release.set()
        self.assertEqual(self.rows.get(timeout=2)["frame"], 1)
        self.assertEqual(self.history, ["v1", "a1"])

    def test_later_encoders_overlap_decode_but_cannot_reorder_history(self):
        started = threading.Event()
        encoded = threading.Event()
        prepared = threading.Event()
        def blocked(x):
            self.history.append(x)
            started.set()
            self.release.wait(3)
            return {"text": x}
        self.backend.respond = blocked
        self.video(1)
        self.audio(1, 1)
        self.assertTrue(started.wait(1))
        self.backend.video = lambda x: encoded.set() or x
        self.backend.audio = lambda x: prepared.set() or x
        self.video(2)
        self.assertTrue(encoded.wait(1))
        self.video(3)
        self.audio(2, 3)
        self.video(4)
        self.video(5)
        self.audio(3, 5)
        self.assertTrue(prepared.wait(1))
        self.assertEqual(self.history, ["v1", "a1"])
        self.release.set()
        rows = [self.rows.get(timeout=2) for _ in range(3)]
        self.assertEqual([r["frame"] for r in rows], [1,3,5])
        self.assertEqual(rows[-1]["dropped"], 2)
        self.assertEqual(self.history, ["v1","a1","v3","a2","v5","a3"])

    def test_backpressure_and_invalid_references(self):
        self.backend.respond = lambda x: self.release.wait(3) and {}
        with self.assertRaises(ValueError):
            self.audio(1,0)
        self.video(1)
        with self.assertRaises(ValueError):
            self.audio(1,2)
        with self.assertRaises(ValueError):
            self.audio(2,1)
        for i in range(1,6):
            self.audio(i,1)
        with self.assertRaises(ValueError):
            self.audio(6,1)

    def test_encoder_failure_aborts_without_generating(self):
        self.backend.video = Mock(side_effect=ValueError("broken"))
        self.video(1)
        self.assertIsInstance(self.aborted.get(timeout=2), ValueError)
        self.assertEqual(self.history, [])

    def test_multiple_replies_in_one_read(self):
        r,w = os.pipe()
        with os.fdopen(r, "rb") as stream, os.fdopen(w,"wb") as writer:
            writer.write(b'{"event":"hello","version":1,"session":"s","image":"png","audio":"pcm16le","rate":16000,"block_ms":1000}\n'
                         b'{"event":"ready","session":"s","block_ms":1000}\n')
            writer.flush()
            link = Link(SimpleNamespace(stdout=stream, stdin=Mock()))
            self.assertTrue(link.available())
            link.start()
            self.assertFalse(link.available())


class TransportTests(unittest.TestCase):
    def test_video_before_audio_and_pending_boundary(self):
        import socket
        from unittest.mock import patch
        from realtime import pipeline
        from realtime.service import session
        from tests.test_realtime import Stub

        seen = threading.Event()
        frames = []
        def observe(image):
            frames.append(image)
            seen.set()
            return 0
        stub = Stub()
        stub.info = dict(stub.info, profile_ms={"split":500})
        stub.stream = lambda: SimpleNamespace(
            video=lambda image: image, audio=lambda audio: audio,
            observe=observe, respond=lambda _: {"text":frames[-1]})
        server, client = socket.socketpair()

        def run():
            with server, patch.dict("sys.modules", {"pipeline":pipeline}):
                session(stub, server)
        worker = threading.Thread(target=run, daemon=True)
        worker.start()
        with client, client.makefile("rb") as reader, client.makefile("wb") as writer:
            link = Link(SimpleNamespace(stdout=reader, stdin=writer))
            link.start("split")
            with self.assertRaises(ValueError):
                link.submit(bytes(16000))
            self.assertEqual(link.video(b"a"), 1)
            self.assertTrue(seen.wait(1))
            self.assertEqual(link.video(b"a"), 1)
            link.submit(bytes(16000))
            link.video(b"b")
            link.submit(bytes(16000))
            with self.assertRaises(RuntimeError):
                link.start()
            self.assertEqual([link.result()["text"] for _ in range(2)], ["YQ==", "Yg=="])
            link.start("split")
            self.assertEqual(link.frame, 0)
            self.assertEqual(link.push(bytes(16000),b"b")["seq"], 1)
            link.start()
            self.assertEqual(link.push(bytes(32000),b"c")["text"], "Yw==")
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())

    def test_late_result_rejected(self):
        link = Link.__new__(Link)
        from collections import deque
        link.pending = deque([(1,3)])
        link.receive = Mock(return_value=dict(seq=1,frame=4))
        with self.assertRaises(RuntimeError):
            link.result()

    def test_desktop_submits_second_packet_before_first_result(self):
        from desktop import Session
        session = Session(1, Mock(), "split")
        link = Mock(block_ms=500)
        sent = []
        link.available.side_effect = lambda: len(sent) >= 2
        link.video.side_effect = lambda frame: sent.append(frame)
        delivered = []
        link.result.side_effect = lambda: delivered.append(len(sent)) or {}
        for n in range(2):
            session.frame = bytes([n])
            session.audio(bytes(16000), 16000)
        replies = session.responses(link)
        next(replies)
        next(replies)
        session.stop()
        self.assertEqual(delivered, [2,2])
        self.assertEqual(sent, [b"\x00", b"\x01"])
        self.assertEqual(link.submit.call_count, 2)
        self.assertEqual(session.inflight, 0)

    def test_motion_during_decode_keeps_boundary_frame(self):
        from desktop import Session
        for profile in ("split", "split-prefix"):
            session = Session(1, Mock(), profile)
            self.assertIsNotNone(session.activity)
            session.inflight = 1
            for i in range(25):
                session.frame = bytes([i])
                session.audio(bytes(640), 16000)
            self.assertEqual(session.units.qsize(), 1)
            unit = session.units.get_nowait()
            self.assertEqual(unit[2:4], (bytes(16000), bytes([24])))
            session.inflight = 0
            session.frame = b"next"
            session.audio(bytes(640), 16000)
            self.assertEqual(session.units.get_nowait()[2:4], (None, b"next"))
