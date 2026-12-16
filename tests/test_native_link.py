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
