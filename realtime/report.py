"""Summarize synthetic traces. Project queue time without using wall-clock replay speed."""
import argparse
import json
import math
from pathlib import Path


def timing(values):
    if not values:
        return None
    values = sorted(values)
    return {f"p{q}": values[math.ceil(q*len(values)/100)-1] for q in (50, 95, 100)}


def summarize(rows):
    if not rows or len({r["session"] for r in rows}) != 1 or any(
            r["seq"] != i for i, r in enumerate(rows, 1)):
        raise ValueError("Expected one contiguous replay")
    period = rows[0].get("block_ms", 1000)
    if period <= 0 or any(r.get("block_ms", 1000) != period for r in rows):
        raise ValueError("Invalid or varying block duration")
    active = [r for r in rows if not r["held"]]
    backlog = 0
    queue = []
    for r in rows:
        queue.append(round(backlog, 2))
        backlog = max(0, backlog + r["ms"] - period)
    return dict(block_ms=period, blocks=len(rows), held=len(rows)-len(active),
                over_budget=sum(r["ms"] > period for r in rows),
                vision_hits=sum(bool(r.get("vision_hit")) for r in active),
                ms=timing([r["ms"] for r in rows]),
                text_ms=timing([r["ms"] for r in active if r["text"]]),
                prefill_ms=timing([r["prefill_ms"] for r in active]),
                decode_ms=timing([r["decode_ms"] for r in active]),
                projected_queue_ms=timing(queue))


def compare(reference, candidate):
    """Reject unmatched inputs. Do not silently drop changed or late answers."""
    base, trial = summarize(reference), summarize(candidate)
    if base["block_ms"] != trial["block_ms"] or len(reference) != len(candidate) or any(
            not a.get("input_sha256") or a["input_sha256"] != b.get("input_sha256")
            or a["turn"] != b["turn"] or a["held"] != b["held"]
            for a,b in zip(reference, candidate)):
        raise ValueError("Replays differ in media, turn boundaries or pacing")
    differences = [a["seq"] for a,b in zip(reference,candidate)
                   if any(a[k] != b[k] for k in ("listen", "end", "text"))]
    return dict(reference=base, candidate=trial, changed_packets=differences,
                replays=candidate[-1].get("graph_replays"),
                capture_ms=candidate[-1].get("capture_ms"),
                evictions=[r["seq"] for r in candidate if r.get("evicted_tokens")])


def read(path):
    return [json.loads(l) for l in path.read_text().splitlines()]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", type=Path)
    parser.add_argument("--against", type=Path, help="Reference JSONL from the same synthetic replay")
    args = parser.parse_args()
    base = read(args.against) if args.against else None
    for path in args.paths:
        rows = read(path)
        print(path.name, json.dumps(summarize(rows) if base is None else compare(base, rows)))
