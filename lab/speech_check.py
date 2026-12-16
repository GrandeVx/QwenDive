"""Replay the same timestamped Parakeet hypotheses on a quiet Spark. No actions."""
import argparse
import json
import secrets
import statistics
import time
from http.client import HTTPConnection
from pathlib import Path

from lab.prefill_check import COUNTERS, delta, metrics, scene
from lab.spark_session import Memory, infer, speech_prefix

GRAPHS = {name: f'flare_graph_launches_total{{kind="{name}"}}'
          for name in ("prefill", "snapshot", "restore")}
SPEECH_COUNTERS = {**COUNTERS, **GRAPHS}


def passed(row):
    if row["vision"] != 1 or row["changed"]["vision"] != 1:
        return False
    if row["mode"] == "image":
        return True
    image = row["requests"][0]["prompt"]
    return any(r["kind"] == "partial" and (r["cached"] or 0) > image for r in row["requests"])


def trial(port, seed, namespace, mode, revisions):
    image = scene(seed)
    memory = Memory(3)
    rows = []

    def measure(messages, kind, **options):
        before = metrics(port, SPEECH_COUNTERS)
        conn = HTTPConnection("127.0.0.1", port, timeout=25)
        start = time.monotonic()
        try:
            answer = infer(conn, messages, grammar='start: "W"', **options)
        finally:
            conn.close()
        ms = round((time.monotonic()-start)*1000)
        counts = delta(before, metrics(port, SPEECH_COUNTERS))
        if not options.get("prefill") and answer.get("reply") != "W":
            raise RuntimeError("Unexpected fixed-token output")
        rows.append(dict(kind=kind, ms=ms, vision=counts["vision"],
                         graphs={name: counts[name] for name in GRAPHS}, **answer))

    def request(**kwargs):
        messages = memory.request(dict(incremental=True, **kwargs), image)
        messages[0]["content"] += f"\nSession {namespace:08d}"
        return messages

    measure(request(finals=[], ms=0, prefill=True), "image", prefill=True)
    for event in revisions:
        final = event["kind"] == "final"
        messages = request(finals=[event["text"]] if final else [], ms=event["ms"],
                           partial=None if final else event["text"])
        prefix = speech_prefix(messages)
        cut = len(prefix.encode("utf-8")) if mode == "native" and prefix else None
        measure(messages, event["kind"], prefix_bytes=cut)
        if mode == "extra" and prefix:
            messages[-1]["content"][-1]["text"] = prefix
            measure(messages, "checkpoint", prefill=True)

    image = scene(seed+1)
    measure(request(finals=[revisions[-1]["text"]], ms=9000), "changed")
    changed = rows.pop()
    return dict(seed=seed, mode=mode, namespace=namespace, requests=rows, changed=changed,
                vision=sum(r["vision"] for r in rows), total_ms=sum(r["ms"] for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--native-text", action="store_true", help="Include patched text anchors on isolated port 18894")
    parser.add_argument("--seed", type=int, default=secrets.randbits(32))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.trials < 1 or args.output.exists():
        parser.error("Use a positive trial count and a new filename")
    events = json.loads((Path(__file__).parent.parent/"fixtures/speech-revisions.json").read_text())
    base = 10000000 + secrets.randbelow(80000000)
    modes = ["image", "extra", "native"] if args.native_text else ["image", "extra"]
    port = 18894 if args.native_text else 8894
    rows = []
    for i in range(args.trials):
        offset = i % len(modes)
        for mode in modes[offset:] + modes[:offset]:
            row = trial(port, args.seed+2*i, base+len(rows), mode, events)
            rows.append(row)
            decisions = [r for r in row["requests"] if r["kind"] in ("partial", "final")]
            print(mode, row["vision"], row["total_ms"], statistics.median(r["ms"] for r in decisions),
                  [r["cached"] for r in decisions], flush=True)
    with args.output.open("x") as f:
        json.dump(rows, f, indent=2)
        f.write("\n")
    return 0 if all(map(passed, rows)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
