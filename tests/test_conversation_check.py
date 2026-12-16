import io
import threading
import unittest
from unittest.mock import patch

from PIL import Image

from lab import conversation_check as chat


def png(color):
    data = io.BytesIO()
    Image.new("RGB", (4, 3), color).save(data, format="PNG")
    return data.getvalue()


class Browser:
    def __init__(self):
        self.frame = png("blue")
        self.points = []

    def png(self):
        return self.frame

    def size(self):
        return 1120, 740

    def click(self, *point):
        self.points.append(point)
        self.frame = png("red")


class ChatTests(unittest.TestCase):
    def setUp(self):
        self.browser = Browser()
        self.requests = []

    def agent(self, *answers):
        responses = iter(answers)

        def ask(**fields):
            self.requests.append(fields)
            return dict(text=next(responses), ended=True)
        return chat.Agent(ask, self.browser, 9)

    def test_native_audio_and_updated_frames(self):
        agent = self.agent("C 250 500", "F", "W")
        self.assertEqual(agent.turn(pcm=b"speech")[0], "F")
        self.assertEqual(agent.turn(pcm=b"correction")[0], "W")
        first, screen, followup = self.requests
        self.assertEqual(self.browser.points, [(280, 370)])
        self.assertNotEqual(first["png"], screen["png"])
        self.assertEqual(first["pcm"], chat.encoded(b"speech"))
        self.assertNotIn("pcm", screen)
        self.assertTrue(all("instruction" not in r and "target" not in r for r in self.requests))
        self.assertEqual([r["reset"] for r in self.requests], [True, False, False])
        self.assertEqual([r["commit"] for r in self.requests], [False, True, True])
        self.assertEqual(followup["pcm"], chat.encoded(b"correction"))

    def test_partial_never_becomes_history(self):
        agent = self.agent("F", "C 10 5", "B")
        agent.turn(pcm=b"speech")
        agent.request(self.browser.png(), preview=True, pcm=b"partial")
        agent.turn(pcm=b"full")
        self.assertEqual([r["commit"] for r in self.requests], [False, True, False])
        self.assertFalse(self.browser.points)

    def test_controls(self):
        with self.assertRaises(ValueError):
            chat.query(None, b"frame", pcm=b"audio", instruction="leak")
        frame = self.browser.png()
        for reply, result in [(dict(text="C 10 20", ended=False), "truncated"),
                              (dict(text="C 10 20.", ended=True), "invalid")]:
            self.assertEqual(chat.perform(self.browser, frame, reply, set()), result)
        self.browser.frame = png("black")
        self.assertEqual(chat.perform(self.browser, frame, dict(text="C 1 1", ended=True), set()), "stale")
        self.assertFalse(self.browser.points)

    def test_repeat_and_finish(self):
        agent = self.agent("C 500 99", "C 500 99", "C 500 99")
        self.assertEqual(agent.turn(pcm=b"speech")[0], "repeat")
        self.assertEqual(len(self.browser.points), 2)

    def test_silence(self):
        self.assertEqual(chat.stream(self.agent(), [bytes(3200)] * 15), [])
        self.assertEqual(self.requests, [])

    def test_overlap_revokes_real_click(self):
        sent, resume, done = threading.Event(), threading.Event(), threading.Event()

        def ask(**fields):
            self.requests.append(fields)
            if len(self.requests) == 1:
                sent.set()
                self.assertTrue(resume.wait(2))
                return dict(text="C 250 250", ended=True)
            return dict(text="W", ended=True)

        def blocks():
            loud = b"\x00\x10" * 1600
            yield loud
            yield from [bytes(3200)] * 6
            self.assertTrue(sent.wait(2))
            yield loud
            resume.set()
            self.assertTrue(done.wait(2))
            yield from [bytes(3200)] * 6

        agent = chat.Agent(ask, self.browser, 9)
        original = agent.turn

        def turn(**fields):
            outcome = original(**fields)
            done.set()
            return outcome

        with patch.object(agent, "turn", turn):
            events = chat.stream(agent, blocks())
        self.assertIn("interrupted", [e.get("stop") for e in events])
        self.assertFalse(self.browser.points)
        self.assertFalse(self.requests[-1]["commit"])


if __name__ == "__main__":
    unittest.main()
