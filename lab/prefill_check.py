"""Run on the Spark. Compare three visual-prefix policies without executing actions."""
import argparse
import base64
import json
import secrets
import statistics
import time
from http.client import HTTPConnection
from pathlib import Path
from urllib.request import urlopen

from lab.qwendive import render
from lab.spark_session import Memory, infer

COUNTERS = {"vision": 'flare_graph_launches_total{kind="vision"}',
            "complete": "flare_requests_completed_total", "failed": "flare_requests_failed_total",
            "admitted": "flare_requests_admitted_total", "cancelled": "flare_requests_cancelled_total"}
PARTIALS = ["Mostrami", "Mostrami il", "Mostrami il pulsante", "Mostrami il pulsante Continua",
            "Mostrami il pulsante Continua sullo schermo", "Mostrami il pulsante Continua se presente"]
MODES = ["baseline", "advance", "native"]


def metrics(port=18894, counters=COUNTERS):
    with urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as response:
        lines = response.read().decode().splitlines()
    values = {row.split()[0]: int(row.split()[1]) for row in lines
              if row and row.split()[0] in counters.values()}
    return {name: values[key] for name, key in counters.items()}


def delta(before, after):
    diff = {k: after[k]-v for k, v in before.items()}
    if (diff["admitted"] != 1 or diff["complete"] != 1 or diff["failed"]
            or diff["cancelled"] or min(diff.values()) < 0):
        raise RuntimeError(f"Unattributable server counters: {diff}. Retry on a quiet endpoint.")
    return diff


def scene(seed):
    return "data:image/png;base64," + base64.b64encode(render((1120, 740), seed, dense=True).png).decode()


def trial(seed, mode, namespace):
    frame, changed = scene(seed), scene(seed+1)
    if changed == frame:
        raise ValueError("Identical test frames")
    memory = Memory(3)
    entries = []
    for i in range(-1 if mode == "advance" else 0, len(PARTIALS)+1):
        replacement = i == len(PARTIALS)
        event = dict(finals=[], partial=PARTIALS[i % len(PARTIALS)], ms=1000+480*i, prefill=i < 0)
        messages = memory.request(event, changed if replacement else frame)
        # Disjoint system prefixes prevent the arms from warming one another.
        messages[0]["content"] += f"\nSession {namespace:08d}"
        before = metrics()
        conn = HTTPConnection("127.0.0.1", 18894, timeout=25)
        start = time.monotonic()
        try:
            result = infer(conn, messages, prefill=i < 0, native=mode == "native", grammar='start: "W"')
        finally:
            conn.close()
        ms = round((time.monotonic()-start)*1000)
        diff = delta(before, metrics())
        if i >= 0 and result.get("reply") != "W":
            raise ValueError("Unexpected output in fixed-token probe")
        entries.append(dict(index=i, ms=ms, vision=diff["vision"], **result))
    check = entries.pop()
    return dict(seed=seed, mode=mode, namespace=namespace, requests=entries, changed=check,
                vision=sum(e["vision"] for e in entries), total_ms=sum(e["ms"] for e in entries))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=3)
    parser.add_argument("--seed", type=int, default=secrets.randbits(32))
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.trials < 1 or args.output.exists():
        parser.error("Use a positive trial count and a new filename")
    base = 10000000 + secrets.randbelow(80000000)
    rows = []
    for i in range(args.trials):
        offset = i % len(MODES)
        for mode in MODES[offset:] + MODES[:offset]:
            row = trial(args.seed+2*i, mode, base+len(rows))
            rows.append(row)
            print(row["seed"], mode, row["vision"], row["total_ms"], row["changed"]["vision"],
                  [e["cached"] for e in row["requests"]], flush=True)
    with args.output.open("x") as f:
        json.dump(rows, f, indent=2)
        f.write("\n")
    for mode in MODES:
        times = [r["ms"] for t in rows if t["mode"] == mode for r in t["requests"] if r["index"] > 0]
        print(mode, "median subsequent ms", statistics.median(times))
    return 0 if all(t["vision"] == (6 if t["mode"]=="baseline" else 1)
                    and t["changed"]["vision"] == 1 for t in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
