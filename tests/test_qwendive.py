import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lab import qwendive as q


class BenchmarkTests(unittest.TestCase):
    endpoint = ["--base-url", "https://example.invalid/v1", "--model", "m"]

    def test_compact(self):
        for mode in ("click", "burst"):
            args = q.parse_args([mode, "--mock", "--compact", "--regex", "--mock-ms", "0"])
            scene = q.Scene(b"", (0, 198, 0, 198), (100, 199))
            body = q.payload(args, scene)
            self.assertEqual(body["max_tokens"], 4)
            self.assertEqual(body["structured_outputs"]["regex"], "W|[0-9]{4}")
            self.assertIn("XXYY", body["messages"][0]["content"][1]["text"])
            args.hyperflare = True
            self.assertEqual(q.payload(args, scene)["grammar"], 'start: "W" | /[0-9]{4}/')
            row, = q.run(args, [scene])
            self.assertEqual((row["compact"], row["reply"], row["result"]), (True, "0099", "hit"))

    def test_percent(self):
        for mode in ("click", "burst"):
            args = q.parse_args([mode, "--mock", "--percent", "--regex", "--mock-ms", "0"])
            scene = q.Scene(b"", (14, 51, 14, 51), (199, 100))
            body = q.payload(args, scene)
            self.assertEqual(body["max_tokens"], 5)
            self.assertEqual(body["structured_outputs"]["regex"], "W|[0-9]{2} [0-9]{2}")
            prompt = body["messages"][0]["content"][1]["text"]
            self.assertIn("horizontal and vertical percentages", prompt)
            self.assertNotRegex(prompt, r"XX|YY|[0-9]{2} [0-9]{2}")
            args.hyperflare = True
            self.assertEqual(q.payload(args, scene)["grammar"], 'start: "W" | /[0-9]{2} [0-9]{2}/')
            row, = q.run(args, [scene])
            self.assertTrue(row["percent"])
            self.assertFalse(row["compact"])
            self.assertEqual((row["reply"], row["result"]), ("07 51", "hit"))

    def test_percent_scoring(self):
        def score(reply, box=(198, 0, 198, 0)):
            return q.score(reply, box, (199, 100), False, percent=True)

        for reply in ("990", "99000", "9 00", "99 0", "100 00", "99  00", "99\t00", "99% 00%",
                      "99\n00", "99\u00a000", " 9900", "9900\n", "9 900", "990 0",
                      "C 99 00", "９９ ００", " 99 00", "99 00\n", "W "):
            self.assertEqual(score(reply), "invalid", reply)
        self.assertEqual(score("99 00"), "hit")
        self.assertEqual(score("9900"), "hit")
        self.assertEqual(score("98 00"), "miss")
        self.assertEqual(score("W"), "miss")
        self.assertEqual(score("W", None), "idle")
        self.assertEqual(score("42 51", None), "false_positive")

    def test_compact_scoring(self):
        def score(reply, box=(198, 0, 198, 0)):
            return q.score(reply, box, (199, 100), False, compact=True)

        for reply in ("", "123", "12345", "C1234", "12 34", "１２３４", " 1234", "1234\n", "W."):
            self.assertEqual(score(reply), "invalid", reply)
        self.assertEqual(score("9900"), "hit")
        self.assertEqual(score("9800"), "miss")
        self.assertEqual(score("0732", (14, 32, 14, 32)), "hit")
        self.assertEqual(score("W"), "miss")
        self.assertEqual(score("W", None), "idle")
        self.assertEqual(score("0000", None), "false_positive")

    def test_manifest(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "images").mkdir()
            q.Image.new("RGB", (400, 200)).save(root / "images/a.png")
            q.Image.new("RGB", (100, 300)).save(root / "b.jpg")
            manifest, output = root / "data.json", root / "results.jsonl"
            items = [dict(image="images/a.png", label="Più", box=[320, 160, 399, 199]),
                     dict(image="b.jpg", label="Next", box=None)]
            manifest.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
            for mode, flags in [("click", []), ("click", ["--compact"]), ("click", ["--percent"]), ("presence", [])]:
                argv = ["qwendive", mode, "--mock", "--mock-ms", "0", "--manifest", str(manifest),
                        "--size", "200x150", "--strict-prompt", "--warmup", "0", "--output", str(output),
                        *flags]
                with patch("sys.argv", argv), patch("sys.stdout", io.StringIO()), \
                        patch.object(q, "render", side_effect=AssertionError), patch.object(q, "urlopen") as send:
                    q.main()
                    send.assert_not_called()
                first, second = map(json.loads, output.read_text().splitlines())
                self.assertEqual((first["image"], first["label"], first["size"], first["box"], first["result"]),
                                 ("a.png", "Più", [200, 100], [160, 80, 199, 99], "hit"))
                self.assertEqual((second["image"], second["size"], second["box"], second["result"]),
                                 ("b.jpg", [50, 150], None, "idle"))
                self.assertNotIn("png", first)
                self.assertNotIn("iVBOR", output.read_text())
                args = q.parse_args(argv[1:])
                for scene in q.load_manifest(manifest, args.size):
                    with q.Image.open(io.BytesIO(scene.png)) as image:
                        self.assertEqual((image.format, image.size), ("PNG", scene.size))
                    prompt = q.payload(args, scene)["messages"][0]["content"][1]["text"]
                    self.assertEqual(prompt.count(scene.label), 2)
                    self.assertNotIn("Continua", prompt)

    def test_invalid_manifest(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "manifest.json"
            q.Image.new("RGB", (10, 10)).save(path.parent / "a.png")
            item = dict(image="a.png", label="Go", box=None)
            boxes = [[0], [1, 0, 0, 1], [-1, 0, 1, 1], [0, 0, 10, 9], [True, 0, 1, 1]]
            invalid = [[], {}, [{}], [dict(item, label=" ")], [dict(item, image="/a.png")]]
            for items in invalid + [[dict(item, box=b)] for b in boxes]:
                path.write_text(json.dumps(items))
                with self.assertRaises(ValueError):
                    q.load_manifest(path, (10, 10))

    def test_manifest_escape(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "data"
            root.mkdir()
            outside = root.parent / "outside.png"
            q.Image.new("RGB", (10, 10)).save(outside)
            (root / "link.png").symlink_to(outside)
            (root / "parent").symlink_to(root.parent, target_is_directory=True)
            path = root / "manifest.json"
            for name in ("../outside.png", "link.png", "parent/outside.png", "."):
                path.write_text(json.dumps([dict(image=name, label="Go", box=None)]))
                with self.subTest(name=name), self.assertRaises(ValueError):
                    q.load_manifest(path, (10, 10))

    def test_invalid_modes(self):
        for options in (["presence", "--compact"], ["presence", "--percent"],
                        ["click", "--compact", "--percent"], ["burst", "--manifest", "x"],
                        ["click", "--manifest", "x", "--dense"]):
            with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                q.parse_args([*options, "--mock"])

    def test_strict_prompt_opt_in(self):
        def prompt(*options):
            args = q.parse_args(["presence", "--mock", *options])
            return q.payload(args, q.Scene(b"", None))["messages"][0]["content"][1]["text"]

        original = 'If there is no button labeled "Continua", reply W. Otherwise reply C. Output only the answer.'
        self.assertEqual(prompt(), original)
        self.assertEqual(prompt("--strict-prompt"),
                         'Only count a clickable button whose entire label is exactly "Continua". '
                         'Ignore headings, plain text, and similar spellings. If uncertain, reply W. ' + original)

    def test_hyperflare(self):
        for mode in ("presence", "click", "burst"):
            args = q.parse_args([mode, "--mock", "--hyperflare", "--regex"])
            body = q.payload(args, q.Scene(b"", None))
            self.assertEqual((body["temperature"], body["top_k"], body["reasoning_effort"]),
                             (0, 1, "off"))
            self.assertNotIn("structured_outputs", body)
            self.assertNotIn("logprobs", body)
            grammar = 'start: "W" | "C"'
            if mode != "presence":
                grammar += ' " " coord " " coord\ncoord: /[0-9]{1,3}|1000/'
            self.assertEqual(body["grammar"], grammar)

    def test_scores_options(self):
        for options in (["presence", *self.endpoint], ["click", "--hyperflare", *self.endpoint],
                        ["presence", "--mock", "--hyperflare"]):
            with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                q.parse_args([*options, "--scores"])

    def test_scores(self):
        args = q.parse_args(["presence", *self.endpoint, "--hyperflare", "--scores"])
        entries = [{"token": "C", "logprob": q.math.log(0.1)},
                   {"token": "W", "logprob": q.math.log(0.4)}]
        choices = [dict(delta={}, logprobs=None),
                   dict(delta={"content": ""}, logprobs={"content": [{"top_logprobs": entries}]}),
                   dict(delta={"content": "C"}, finish_reason="stop")]
        data = b"".join(b"data: " + json.dumps({"choices": [c]}).encode() + b"\n\n"
                        for c in choices)
        with patch.object(q, "urlopen", return_value=io.BytesIO(data)) as send, \
                patch.dict(q.os.environ, {"QWENDIVE_API_KEY": "dedicated"}):
            row, = q.run(args, [q.Scene(b"", (1, 2, 3, 4))])
        request = send.call_args.args[0]
        self.assertEqual(request.get_header("Authorization"), "Bearer dedicated")
        body = json.loads(request.data)
        self.assertTrue(body["logprobs"])
        self.assertEqual(body["logprob_token_ids"], [54, 34])
        self.assertNotIn("grammar", body)
        self.assertTrue(row["hyperflare"] and row["scores"])
        self.assertEqual(row["result"], "hit")
        self.assertAlmostEqual(row["p_wait_wc"], 0.8)
        self.assertAlmostEqual(row["mass_wc"], 0.5)
        self.assertEqual(q.presence_scores([dict(token=t, logprob=-1000) for t in "WC"]),
                         dict(p_wait_wc=0.5, mass_wc=0))

    def test_missing_scores(self):
        args = q.parse_args(["presence", *self.endpoint, "--hyperflare", "--scores"])
        data = b'data: {"choices":[{"delta":{"content":"W"},"finish_reason":"stop"}]}\n\n'
        with patch.object(q, "urlopen", return_value=io.BytesIO(data)):
            row, _ = q.measure(args, q.Scene(b"", None), 0)
        self.assertEqual(row["result"], "error")
        self.assertIn("W and C", row["error"])
        with self.assertRaisesRegex(ValueError, "W and C"):
            q.presence_scores([dict(token="C", logprob=-1)])

    def test_same_scene_and_payload(self):
        click = q.parse_args(["click", "--mock", "--regex"])
        presence = q.parse_args(["presence", "--mock"])
        scene = q.render(click.size, click.seed)
        self.assertEqual(scene, q.render(presence.size, presence.seed))
        a, b = q.payload(click, scene), q.payload(presence, scene)
        self.assertEqual(a["messages"][0]["content"][0], b["messages"][0]["content"][0])
        self.assertEqual((a["max_tokens"], b["max_tokens"]), (12, 1))
        self.assertEqual(a["structured_outputs"]["regex"], q.CLICK)
        self.assertNotIn("structured_outputs", b)
        self.assertFalse(a["chat_template_kwargs"]["enable_thinking"])

    def test_dense_scenes(self):
        args = q.parse_args(["click", "--mock", "--dense", "--mock-ms", "0", "--seed", "0"])
        scenes = [q.render(args.size, seed, args.dense) for seed in range(8)]
        self.assertEqual(scenes[0], q.render(args.size, 0, dense=True))
        self.assertGreater(len({s.box for s in scenes if s.box}), 1)
        for seed, row in enumerate(q.run(args, scenes)):
            self.assertTrue(row["dense"])
            present = q.render(args.size, seed).box is not None
            self.assertEqual(row["result"], "hit" if present else "idle")

    def test_dense_labels(self):
        for seed in (0, 1):
            with patch.object(q.ImageDraw, "Draw") as draw:
                scene = q.render((640, 360), seed, dense=True)
            heading, *labels = [call.args[1] for call in draw.return_value.text.call_args_list]
            boxes = [call.args[0] for call in draw.return_value.rectangle.call_args_list]
            self.assertEqual(heading, "Continua")
            self.assertEqual(len(boxes), 16)
            self.assertEqual([box for box, label in zip(boxes, labels) if label == "Continua"],
                             [scene.box] if scene.box else [])
            for i, (x1, y1, x2, y2) in enumerate(boxes):
                self.assertTrue(0 <= x1 < x2 < 640 and 0 <= y1 < y2 < 360)
                for left, top, right, bottom in boxes[:i]:
                    self.assertTrue(x2 < left or right < x1 or y2 < top or bottom < y1)

    def test_dense_size(self):
        self.assertFalse(q.parse_args(["click", "--mock", "--size", "240x120"]).dense)
        for size in ("639x360", "640x359"):
            with patch("sys.stderr", io.StringIO()), self.assertRaises(SystemExit):
                q.parse_args(["click", "--mock", "--dense", "--size", size])

    def test_scoring(self):
        box = (10, 20, 40, 60)
        size = (101, 101)
        for reply, result in [("W", "miss"), ("C 100 200", "hit"),
                              ("C 400 600", "hit"), ("C 410 600", "miss"),
                              ("C 1001 0", "invalid"), ("C", "invalid"),
                              ("W please", "invalid"), ("", "invalid")]:
            self.assertEqual(q.score(reply, box, size, False), result)
        self.assertEqual(q.score("W", None, size, False), "idle")
        self.assertEqual(q.score("C 0 0", None, size, False), "false_positive")
        self.assertEqual(q.score("C", box, size, True), "hit")
        self.assertEqual(q.score("C", None, size, True), "false_positive")
        self.assertEqual(q.score("C 0 0", box, size, True), "invalid")

    def test_sse_timing(self):
        events = [dict(role="assistant"), dict(reasoning_content="hidden"),
                  dict(content=" "), dict(content="C 10 2"), dict(content="00")]
        data = b": ping\r\n\r\n"
        for delta in events:
            data += b"data: " + json.dumps({"choices": [{"delta": delta}]}).encode() + b"\n\n"
        data += b"data: [DONE]\n\n"
        args = q.parse_args(["click", *self.endpoint])
        with patch.object(q, "urlopen", return_value=io.BytesIO(data)) as send, \
                patch.dict(q.os.environ, {"OPENAI_API_KEY": "other"}, clear=True), \
                patch.object(q.time, "perf_counter", side_effect=[1, 2, 3]):
            row, _ = q.measure(args, q.Scene(b"", None), 0.5)
        self.assertIsNone(send.call_args.args[0].get_header("Authorization"))
        self.assertEqual(send.call_args.args[0].full_url, "https://example.invalid/v1/chat/completions")
        self.assertEqual(row["reply"], " C 10 200")
        self.assertEqual((row["queue_ms"], row["first_ms"], row["action_ms"]), (500, 1500, 2500))

    def test_sse_finish_and_truncation(self):
        data = b'data: {"choices":[{"delta":{"content":"W"},"finish_reason":"length"}]}\n\n'
        self.assertEqual(list(q.stream_content(io.BytesIO(data))), ["W"])
        with self.assertRaises(ValueError):
            list(q.stream_content(io.BytesIO(b'data: {"choices":[{"delta":{"content":"C"}}]}\n\n')))

    def test_burst(self):
        args = q.parse_args(["burst", "--mock"])
        clock = 0.0

        def advance(seconds):
            nonlocal clock
            clock += seconds

        with patch.object(q.time, "perf_counter", lambda: clock), patch.object(q.time, "sleep", advance):
            rows = list(q.run(args, [q.Scene(b"", None)] * 6))
        self.assertEqual([r["index"] for r in rows if "stale" in r], [0, 2, 4, 5])
        self.assertEqual(rows[2]["queue_ms"], 20)
        counts = q.summarize(rows)
        self.assertEqual((counts["dropped"], counts["stale"], counts["fresh_correct"]), (2, 3, 1))

    def test_accuracy(self):
        rows = [dict(result=r, box=None, stale=False, first_ms=2, action_ms=3)
                for r in ("idle", "false_positive", "invalid", "error")]
        stats = q.summarize(rows)
        self.assertEqual(stats["accuracy"], 0.25)
        self.assertEqual(stats["false_positives"], 1)
        self.assertEqual(stats["fresh_hit_action_ms"], dict(p50=None, p95=None))
        rows.extend(dict(result=r, box=(1, 2, 3, 4), stale=stale, first_ms=2, action_ms=ms)
                    for r, stale, ms in [("hit", False, 10), ("hit", False, 20),
                                         ("hit", True, 80), ("miss", False, 90)])
        rows.append(dict(result="dropped", box=(1, 2, 3, 4)))
        stats = q.summarize(rows)
        self.assertEqual((stats["targets"], stats["hits"], stats["fresh_hits"]), (4, 3, 2))
        self.assertEqual(stats["fresh_hit_action_ms"], dict(p50=10, p95=20))


if __name__ == "__main__":
    unittest.main()
