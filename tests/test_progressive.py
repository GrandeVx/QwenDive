import base64
import hashlib
import tempfile
from pathlib import Path
from contextlib import nullcontext
import socket
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from realtime import pipeline
from realtime.duplex import AudioUnit, TurnGate
from realtime.link import Link
from realtime.service import session
from tests.test_realtime import Stub


class ProgressiveTests(unittest.TestCase):
    def setUp(self):
        self.d = SimpleNamespace(current_turn_ended=True, _streaming_generate_count=0)
        self.unit = AudioUnit(early=True)
        self.gate = TurnGate()

    def feed(self, loud):
        return self.unit.advance(self.gate, self.d, (b"\x00\x04" if loud else b"\0\0") * 1600)

    def test_fixed_decisions_keep_early_tokens(self):
        self.unit = AudioUnit()
        results = [self.feed(n == 0) for n in range(5)]
        self.assertEqual([close for close,_ in results], [False]*4 + [True])
        self.assertFalse(results[-1][1]["forced_listen"])

    def test_idle_cadence_and_early_release(self):
        self.assertEqual([self.feed(False)[0] for _ in range(5)], [False]*4 + [True])
        self.feed(True)
        self.feed(False)
        close, flags = self.feed(False)
        self.assertFalse(close)
        self.assertTrue(flags["forced_listen"])
        close, flags = self.feed(False)
        self.assertTrue(close)
        self.assertFalse(flags["forced_listen"])
        self.gate.after(dict(end=True))
        self.assertTrue(self.feed(False)[1]["forced_listen"])

    def test_interruption_and_resumed_speech(self):
        self.d.current_turn_ended = False
        close, flags = self.feed(True)
        self.assertTrue(close and flags["interrupted"])
        self.assertTrue(self.d.current_turn_ended)
        for loud in (False, False, True, True, True):
            self.assertTrue(self.feed(loud)[1]["forced_listen"])

    def test_broken_sample_sequence(self):
        packets = pipeline.AudioPackets()
        for index, n in [(2,640), (1,639)]:
            with self.assertRaises(ValueError):
                packets.accept(dict(op="sample", index=index, audio=base64.b64encode(bytes(n))))
        self.assertEqual(packets.index, 0)

    def unit_backend(self):
        class Token(list):
            def record_stream(self, stream):
                pass

        torch = SimpleNamespace(inference_mode=lambda:lambda f:f,
                                cuda=SimpleNamespace(stream=lambda _: nullcontext()),
                                cat=lambda chunks:sum(chunks, []))
        with patch.dict("sys.modules", {"torch":torch, "worker":Mock()}):
            from realtime.venus_stream import Stream
        backend = Stream.__new__(Stream)
        backend.engine = SimpleNamespace(gate=self.gate)
        backend.unit, backend.d, backend.history = self.unit, self.d, Mock()
        backend.preview = backend.unit_prefix = None
        backend.tail, backend.prefix = [], ["start","old","image_end"]
        backend.tokens = [0,1,2,"listen","end"]
        self.d.audio_chunk_idx = 0
        decoder = self.d.decoder = Mock()
        kv = ["system"]
        decoder.get_cache_length.side_effect = lambda:len(kv)
        decoder.kv.commit.side_effect = lambda n:kv.__delitem__(slice(n,None))
        decoder.kv.feed.side_effect = lambda seq, logits:kv.extend(seq)
        return backend, Token, kv

    def test_stale_boundary_is_listen_only_and_missing_suffix_is_kept(self):
        backend, Token, kv = self.unit_backend()
        backend.unit = AudioUnit()
        backend.images = {}
        backend.hits = 0
        self.d.decoder.kv.replays = 0
        self.d.decoder.kv.captures_ms = 0
        self.gate.pending = True
        for i in range(5):
            row = backend.respond((Token([i]), bytes(3200), 0), defer=i in (1,2), cancelled=lambda:1.)
        self.assertTrue(row["superseded"])
        self.assertTrue(row["forced_listen"])
        self.assertFalse(self.gate.pending)
        self.assertEqual(kv, ["system", *backend.prefix, 0,1,2,3,4,"listen","end"])
        self.d.decoder.kv.commit.assert_not_called()

    def test_unfinished_unit_rewrites_only_its_own_suffix(self):
        backend, Token, kv = self.unit_backend()
        decoder = self.d.decoder
        for i in range(10):
            if i == 2:
                backend.prefix = ["start","new","image_end"]
            row = backend.respond((Token([i]), bytes(3200), 0), defer=i in (1,4,5,6,7,8,9))
            self.assertEqual(row["unit_closed"], i % 5 == 4)
            self.assertEqual(row["deferred"], i in (1,5,6,7,8))
        self.assertEqual(kv, ["system", *backend.prefix, 0,1,2,3,4,"listen","end",
                              *backend.prefix, 5,6,7,8,9,"listen","end"])
        self.assertEqual(decoder.native.register_unit_start.call_count, 2)
        self.assertEqual(decoder.register_unit_end.call_count, 2)

    def test_visible_caption_timing_and_input_validation(self):
        from lab.stream_check import conversation
        pcm = b"\x00\x04"*1600 + bytes(28800)
        packet = dict(session=0, turn="first", audio=base64.b64encode(pcm),
                      image=base64.b64encode(b"image"),
                      digest=hashlib.sha256(pcm+b"image").hexdigest())
        rows = [dict(seq=i+1, audio=1, block_ms=100, end=i==5, stale=False,
                     since_start_ms=110+i*100, deferred=False, prepared=False, refreshed=False,
                     delay=10, videos=int(i==0)) for i in range(10)]
        rows[5]["caption"] = "Lily Adams"
        cases = [("default", [("first", [], "", ["Lily Adams"], 1)])]
        with tempfile.TemporaryDirectory() as tmp, patch("lab.stream_check.CASES", cases), patch(
                "lab.stream_check.replay", return_value=rows):
            result = conversation("progressive", [packet], Path(tmp))
            self.assertEqual(result["matches"], 1)
            self.assertEqual(result["turns"]["first"]["first_ms"], 510)
            with self.assertRaises(ValueError):
                conversation("progressive", [dict(packet, digest="bad")], Path(tmp))

    def test_samples_and_reset_over_socket(self):
        stub = Stub()
        stub.info = dict(stub.info, profile_ms={"progressive":100})
        pcm = []
        stub.stream = lambda: SimpleNamespace(video=lambda x:x, observe=lambda _:0,
            audio=base64.b64decode, respond=lambda raw, defer:pcm.append(raw) or {"text":""})
        server, client = socket.socketpair()
        client.settimeout(3)
        def run():
            with server:
                session(stub, server)
        with patch.dict("sys.modules", pipeline=pipeline), client, client.makefile("rb") as reader, client.makefile("wb") as writer:
            worker = threading.Thread(target=run, daemon=True)
            worker.start()
            link = Link(SimpleNamespace(stdout=reader, stdin=writer))
            link.start("progressive")
            link.video(b"old")
            self.assertFalse(link.sample(bytes(640)))
            link.start("progressive")
            link.video(b"first")
            for n in range(5):
                if n == 3:
                    link.video(b"last")
                self.assertEqual(link.sample(bytes([n])*640), n == 4)
            self.assertEqual(link.result()["frame"], 2)
            self.assertEqual(link.push(bytes(3200), b"last")["seq"], 2)
        worker.join(timeout=2)
        self.assertFalse(worker.is_alive())
        self.assertEqual(pcm, [b"".join(bytes([n])*640 for n in range(5)), bytes(3200)])
