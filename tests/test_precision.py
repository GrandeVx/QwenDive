import base64
import hashlib
import io
import json
import random
import tempfile
import unittest
from collections import Counter
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from lab import precision as p


def response(reply="C", scores=None):
    if scores is None:
        scores = {"W": -3.2, "?": -7, "C": -0.05, " C": -9}
    top = [dict(token=k, logprob=v) for k, v in scores.items()]
    choice = dict(message=dict(content=reply), logprobs=dict(content=[dict(top_logprobs=top)]))
    return io.BytesIO(json.dumps(dict(choices=[choice], usage=dict(
        cached_tokens=99, prompt_tokens_details=dict(cached_tokens=0)))).encode())


class PrecisionTests(unittest.TestCase):
    def test_default_corpus(self):
        counts = Counter()
        ids, hashes = set(), set()
        for row, image in p.cases(572979, 400, 600):
            counts[row["split"], row["variant"]] += 1
            self.assertEqual(row["expected"], "C" if row["variant"] == "positive" else "W")
            self.assertEqual(row["image_hash"], hashlib.sha256(image).hexdigest())
            ids.add(row["case_id"])
            hashes.add(row["image_hash"])
        self.assertEqual(len(ids), 1000)
        self.assertEqual(len(hashes), 1000)
        for split, half in (("calibration", 200), ("holdout", 300)):
            self.assertEqual(counts[split, "positive"], half)
            negatives = [counts[split, v] for v in p.NEGATIVES]
            self.assertEqual(sum(negatives), half)
            self.assertLessEqual(max(negatives) - min(negatives), 1)

    def test_independent_splits(self):
        rows = list(p.cases(42, 12, 12))
        self.assertEqual(rows[:12], list(p.cases(42, 12, 24))[:12])
        self.assertEqual(rows[12:], list(p.cases(42, 24, 12))[24:])
        self.assertNotEqual(rows, list(p.cases(43, 12, 12)))

    def test_geometry_and_labels(self):
        rng = random.Random(123)
        rectangle = ImageDraw.ImageDraw.rounded_rectangle
        text = ImageDraw.ImageDraw.text
        with patch.object(ImageDraw.ImageDraw, "rounded_rectangle", autospec=True, side_effect=rectangle) as box, \
                patch.object(ImageDraw.ImageDraw, "text", autospec=True, side_effect=text) as write:
            for variant in ("positive", *p.NEGATIVES):
                for label in p.LABELS:
                    box.reset_mock()
                    image = Image.open(io.BytesIO(p.render(rng, variant, label, 123456)))
                    (draw, xy, shown, _), kwargs = write.call_args
                    bounds = draw.textbbox(xy, shown, **kwargs)
                    if variant in ("heading", "status"):
                        box.assert_not_called()
                        frame = (0, 0, *image.size)
                    else:
                        frame = box.call_args.args[1]
                        x, y = image.width // 2, image.height // 2
                        inside = frame[0] < x < frame[2] and frame[1] < y < frame[3]
                        self.assertEqual(inside, variant != "off_center")
                        self.assertEqual(shown == label, variant not in ("lookalike", "unrelated"))
                    self.assertTrue(frame[0] < bounds[0] < bounds[2] < frame[2])
                    self.assertTrue(frame[1] < bounds[1] < bounds[3] < frame[3])
                    self.assertGreater(frame[1] if box.called else bounds[1], 21)

    def test_mac_request(self):
        swift = Path(__file__).parent.parent.joinpath("mac").joinpath("qwendive.swift").read_text()
        prompt = swift.split('var prompt = center != nil ? """\n')[1].split('    """')[0]
        prompt = prompt.strip().replace("\n    ", "\n").replace(r"\(String(reflecting: label))", '"Save"')
        with patch.object(p, "urlopen", return_value=response("?")) as post:
            result = p.measure("http://localhost/v1/", "Save", b"crop")
        request = post.call_args.args[0]
        self.assertEqual(request.full_url, "http://localhost/v1/chat/completions")
        body = json.loads(request.data)
        self.assertEqual(body.pop("messages"), [dict(role="user", content=[
            dict(type="image_url", image_url=dict(url="data:image/png;base64," + base64.b64encode(b"crop").decode())),
            dict(type="text", text=prompt)])])
        self.assertEqual(body, dict(model="Qwen4-35B-A3B", stream=False, temperature=0, top_k=1,
                                    reasoning_effort="off", chat_template_kwargs=dict(enable_thinking=False),
                                    max_tokens=1, grammar='start: "C" | "W" | "?"',
                                    logprobs=True, logprob_token_ids=[54, 34, 30]))
        self.assertEqual(result["reply"], "?")
        self.assertEqual(result["cached_tokens"], 0)
        self.assertEqual(result["logprobs"], {"W": -3.2, "?": -7, "C": -0.05})

    def test_invalid_responses(self):
        for bad in [response(" C"), response("W\n"), response(""), response(None),
                    response(scores={" C": -1, "W": 0, "?": -4}),
                    *(response(scores={"C": v, "W": 0, "?": -1})
                      for v in (float("nan"), float("-inf"), None, True, "-1"))]:
            with patch.object(p, "urlopen", return_value=bad), self.assertRaises(ValueError):
                p.measure("http://localhost", "Save", b"crop")

    def test_resume(self):
        with tempfile.TemporaryDirectory() as tmp, redirect_stdout(io.StringIO()), \
                redirect_stderr(io.StringIO()) as errors, patch.object(p, "urlopen") as post:
            path = Path(tmp) / "results.jsonl"
            args = ["--output", str(path), "--calibration", "2", "--holdout", "2"]
            post.side_effect = [response(), TimeoutError("timeout")]
            with self.assertRaises(SystemExit):
                p.main(args)
            self.assertIn("572979-calibration-0001", errors.getvalue())
            first = path.read_text()
            self.assertEqual(len(first.splitlines()), 1)
            post.reset_mock()
            with self.assertRaises(SystemExit):
                p.main(args)
            for key in ("seed", "case_id", "image_hash", "reply"):
                path.write_text(json.dumps({**json.loads(first), key: "bad"}) + "\n")
                with self.assertRaises(SystemExit):
                    p.main(args + ["--resume"])
            post.assert_not_called()
            path.write_text(first)
            post.side_effect = [response("W") for _ in range(3)]
            p.main(args + ["--resume"])
            p.main(args + ["--resume"])
            self.assertEqual(post.call_count, 3)
            self.assertTrue(path.read_text().startswith(first))
            rows = list(map(json.loads, path.read_text().splitlines()))
            self.assertEqual([r["case_id"] for r in rows], [r["case_id"] for r, _ in p.cases(572979, 2, 2)])


if __name__ == "__main__":
    unittest.main()
