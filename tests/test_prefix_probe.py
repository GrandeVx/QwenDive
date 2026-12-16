import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageChops

from lab import prefix_probe as probe


class PrefixTests(unittest.TestCase):
    def test_scenes(self):
        reference, samples = probe.scenes(42, 40)
        self.assertEqual((reference, samples), probe.scenes(42, 40))
        labels, full, patches = zip(*samples)
        self.assertEqual(labels.count("Continua"), 20)
        self.assertEqual(set(labels), {"Continua", "Continuo", "Continui", "Annulla", "disabled", "plain"})
        self.assertEqual(len(set(patches)), 40)
        base = Image.open(io.BytesIO(reference))
        left, top, _, _ = ImageChops.difference(base, Image.open(io.BytesIO(full[0]))).getbbox()
        for screen, tile in zip(full, patches):
            expected = base.copy()
            expected.paste(Image.open(io.BytesIO(tile)), (left // 320 * 320, top // 144 * 144))
            self.assertIsNone(ImageChops.difference(expected, Image.open(io.BytesIO(screen))).getbbox())

    def test_serial_requests(self):
        requests = []

        def send(request, timeout):
            self.assertEqual(request.full_url, "http://127.0.0.1:8894/v1/chat/completions")
            self.assertFalse(request.has_header("Authorization"))
            body = json.loads(request.data)
            self.assertEqual(body["model"], "Qwen4-35B-A3B")
            self.assertFalse(body["stream"])
            self.assertEqual((body["top_k"], body["max_tokens"], body["reasoning_effort"]), (1, 1, "off"))
            self.assertNotIn("grammar", body)
            requests.append(body["messages"])
            usage = dict(prompt_tokens=250, prompt_tokens_details=dict(image_tokens=200, cached_tokens=0))
            if len(requests) == 1:
                usage["prompt_tokens_details"] = dict(multimodal_tokens=dict(image=188), cached_tokens=0)
            if len(requests) == 5:
                usage = {}
            if len(requests) == 6:
                usage["prompt_tokens_details"]["cached_tokens"] = 192
            reply = "C"
            if len(requests) == 7:
                usage = dict(prompt_tokens=999)
                reply = " C"
            return io.BytesIO(json.dumps(dict(choices=[dict(message=dict(content=reply))], usage=usage)).encode())

        ticks = [0, 1] * 6 + [0, 9, 0, 2, 0, 3]
        with patch.object(probe, "urlopen", send), patch.object(probe.time, "perf_counter", side_effect=ticks):
            rows, summaries = self.run_probe()
        self.assertEqual([r["mode"] for r in rows],
                         [mode for mode in ("full", "patch", "prefix", "anchored") for _ in range(2)])
        self.assertTrue(all(not r["grammar"] for r in rows))
        self.assertEqual([s["accuracy"] for s in summaries], [0.5] * 4)
        self.assertEqual([r["cached_tokens"] for r in rows], [0, 0, 0, 0, None, 192, 0, 0])
        self.assertEqual(summaries[2]["cache_reports"], 1)
        self.assertEqual((rows[0]["prompt_tokens"], rows[0]["image_tokens"]), (250, 188))
        self.assertEqual(rows[1]["image_tokens"], 200)
        parts = [messages[0]["content"] for messages in requests]
        self.assertEqual(len({content[0]["text"] for content in parts}), 3)
        self.assertEqual(parts[4][:2], parts[5][:2])
        self.assertTrue(parts[4][0]["text"].startswith("prefix 7. "))
        ack = dict(type="text", text="Reply W to acknowledge the reference screenshot.")
        self.assertEqual(requests[6], [dict(role="user", content=parts[4][:2] + [ack])])
        for i in range(2):
            self.assertEqual(parts[i + 2][1], parts[i + 4][2])
            self.assertEqual(len({r["variant"] for r in rows[i::2]}), 1)
            self.assertEqual(requests[7 + i], [requests[6][0], dict(role="assistant", content=" C"),
                                               dict(role="user", content=parts[4 + i][2:])])
        anchored = summaries[-1]
        self.assertEqual(anchored["setup"]["usage"], dict(prompt_tokens=999))
        self.assertEqual(anchored["setup"]["reply"], " C")
        self.assertEqual(anchored["setup"]["wall_ms"], 9000)
        self.assertEqual(anchored["requests"], 2)
        self.assertEqual(anchored["wall_ms"], dict(p50=2000, p95=3000))
        self.assertEqual(anchored["first_ms"], 2000)
        self.assertNotIn("base64", json.dumps([rows, summaries]))

    def run_probe(self, *args):
        with TemporaryDirectory() as tmp, patch("sys.stdout", io.StringIO()) as out:
            path = Path(tmp) / "rows.jsonl"
            probe.main(["--seed", "7", "--trials", "2", "--output", str(path), *args])
            rows = list(map(json.loads, path.read_text().splitlines()))
            return rows, list(map(json.loads, out.getvalue().splitlines()))

    def test_grammar_and_raw_scores(self):
        samples = [("Continua", b"a", b"b"), ("plain", b"c", b"d")]
        replies = iter(["C", "C", " C", "W\n", "W", "W", "W", "C", "W"])

        def send(request, timeout):
            self.assertEqual(json.loads(request.data)["grammar"], probe.q.PRESENCE_GRAMMAR)
            return io.BytesIO(json.dumps(dict(choices=[dict(message=dict(content=next(replies)))])).encode())

        with patch.object(probe, "scenes", return_value=(b"ref", samples)), patch.object(probe, "urlopen", send):
            rows, summaries = self.run_probe("--grammar")
        self.assertTrue(all(r["grammar"] for r in rows + summaries))
        self.assertEqual([(s["hits"], s["false_positives"], s["invalid"], s["accuracy"]) for s in summaries],
                         [(1, 1, 0, 0.5), (0, 0, 2, 0), (0, 0, 0, 0.5), (1, 0, 0, 1)])

    def test_empty_acknowledgement(self):
        with patch.object(probe, "scenes", return_value=(b"ref", [("plain", b"a", b"b")] * 2)), \
                patch.object(probe, "measure", return_value=dict(reply="", wall_ms=1, cached_tokens=None,
                                                               prompt_tokens=None, image_tokens=None)) as measure:
            with self.assertRaisesRegex(ValueError, "Empty reference"):
                self.run_probe()
            self.assertEqual(measure.call_count, 7)


if __name__ == "__main__":
    unittest.main()
