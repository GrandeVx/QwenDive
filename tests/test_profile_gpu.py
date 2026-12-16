import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lab import profile_gpu as p
from lab import qwendive as q


def metrics(n):
    lines = ["# HELP ignored", f"flare_requests_completed_total {n}",
             f"flare_cache_reused_tokens_total {12*n}", f"flare_generated_tokens_total {2*n}",
             f"flare_prefill_tokens_total {40*n}"]
    for kind, count, ns in [("vision", 1, 0), ("prefill", 1, 1500000),
                            ("speculative", 2, 3456000), ("decode", 0, 0)]:
        lines.extend([f'flare_graph_launches_total{{kind="{kind}"}} {count*n}',
                      f'flare_replay_gpu_samples_by_kind_total{{kind="{kind}"}} {count*n}',
                      f'flare_replay_gpu_nanoseconds_by_kind_total{{kind="{kind}"}} {ns*n}'])
    return "\n".join(lines)


class ProfileTests(unittest.TestCase):
    endpoint = ["--base-url", "http://127.0.0.1:8080/api/v1/", "--model", "m"]

    def test_serial(self):
        events = []
        counts = iter([8, 9, 10, 11])

        def scrape(url, timeout):
            self.assertEqual(url, "http://127.0.0.1:8080/api/metrics")
            events.append("read")
            return io.BytesIO(metrics(next(counts)).encode())

        def generate(args, scene, scores):
            events.append("infer")
            return ["W" if scene.box is None else "C"]

        with TemporaryDirectory() as tmp:
            output = Path(tmp) / "rows.jsonl"
            with patch.object(p, "urlopen", scrape), patch.object(q, "generate", generate), \
                    patch("sys.stdout", new_callable=io.StringIO) as stdout:
                p.main(["presence", *self.endpoint, "--dense", "--seed", "43", "--warmup", "1",
                        "--trials", "2", "--output", str(output)])
            rows = list(map(json.loads, output.read_text().splitlines()))
            summary = json.loads(stdout.getvalue())
        self.assertEqual(events, ["infer"] + ["read", "infer", "read"] * 2)
        self.assertEqual([r["seed"] for r in rows], [43, 44])
        self.assertEqual(summary["accuracy"], 1)
        self.assertEqual([r["result"] for r in rows], ["hit", "idle"])
        for row in rows:
            self.assertTrue(row["dense"])
            self.assertEqual(row["gpu_ms"], dict(vision=0, prefill=1.5, speculative=3.456))
            self.assertEqual(row["gpu_samples"]["speculative"], 2)
            self.assertEqual([row[k] for k in p.COUNTERS], [1, 12, 2, 40])
            self.assertEqual(row["vision_launches"], 1)
            self.assertEqual(summary["gpu_ms"][row["result"]]["prefill"]["p95"], 1.5)

    def test_compact_manifest(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            q.Image.new("RGB", (240, 120)).save(root / "a.png")
            manifest = root / "items.json"
            manifest.write_text('[{"image":"a.png","label":"Next","box":[0,0,10,10]}]')
            output = root / "out.jsonl"
            with patch.object(p, "urlopen", side_effect=[io.BytesIO(metrics(n).encode()) for n in (1, 2)]), \
                    patch.object(q, "generate", return_value=["0000"]), patch("sys.stdout", io.StringIO()):
                p.main(["click", *self.endpoint, "--manifest", str(manifest), "--compact",
                        "--warmup", "0", "--output", str(output)])
            row = json.loads(output.read_text())
            self.assertEqual((row["image"], row["compact"], row["result"]), ("a.png", True, "hit"))

    def test_reject_unsupported(self):
        for argv in [["burst", *self.endpoint], ["click", "--mock"],
                     ["click", "--base-url", "http://example.org/v1", "--model", "m"]]:
            with self.assertRaises(SystemExit):
                p.main(argv)

    def test_bad_metrics(self):
        with self.assertRaisesRegex(ValueError, "patch"):
            p.parse_metrics("flare_requests_completed_total 3")
        before = p.parse_metrics(metrics(3))
        for n in (3, 5):
            with self.assertRaisesRegex(ValueError, "one completed"):
                p.delta(before, p.parse_metrics(metrics(n)))
        after = p.parse_metrics(metrics(4))
        after["ns"]["prefill"] = 0
        with self.assertRaisesRegex(ValueError, "reset"):
            p.delta(before, after)
        after = p.parse_metrics(metrics(4))
        after["samples"]["vision"] = 3
        with self.assertRaisesRegex(ValueError, "differ"):
            p.delta(before, after)
        after["samples"] = before["samples"]
        with self.assertRaisesRegex(ValueError, "no GPU"):
            p.delta(before, after)


if __name__ == "__main__":
    unittest.main()
