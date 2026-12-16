"""Aggregate completed live suite traces. Each unit contributes once to timing percentiles."""
import argparse
import json
import math
from pathlib import Path


def percentile(rows, key, q):
    values = sorted(r[key] for r in rows)
    return values[math.ceil(q * len(values)) - 1]


def report(folder):
    data = json.loads((folder / "summary.json").read_text())
    if data["smoke"] or not data["execute"] or not data["trials"]:
        raise ValueError(f"{folder} has no live execution suite")
    recognition = data["recognition"]
    summary = dict(run=folder.name, grammar=data.get("grammar", False), seed=data["seed"],
                   errors=sum(r["errors"] for r in recognition), words=sum(r["words"] for r in recognition),
                   recognition=recognition, intents=data["intents"], periods=[])
    for ms in sorted({t["ms"] for t in data["trials"]}, reverse=True):
        group = [t for t in data["trials"] if t["ms"] == ms]
        if sorted(t["name"] for t in group) != sorted(["idle", "status", "combined", "correction", "cancel", "memory"]):
            raise ValueError(f"Incomplete suite for {ms} ms")
        units = []
        scenes = {}
        for trial in group:
            name = trial["name"]
            path = folder / f"{name}-{ms}" / "trace.jsonl"
            rows = [json.loads(line) for line in path.read_text().splitlines()]
            if [r["unit"] for r in rows] != list(range(1, trial["units"]+1)):
                raise ValueError(f"Incomplete trace {path}")
            for row in rows:
                row["lag_ms"] = row["result_ms"] - row["scheduled_ms"]
            units.extend(rows)
            details = {key: trial[key] for key in ("state_ok", "model_completed", "filters", "changes",
                                                    "menu", "editing", "outcomes")}
            details["text_units"] = sum(bool(r["text"].strip()) for r in rows)
            details["responses"] = [dict(ms=r["result_ms"], text=r["text"], outcome=r["outcome"])
                                    for r in rows if r["outcome"] != "listen"]
            if name == "idle":
                details["silent_ok"] = all(r["listen"] or r["outcome"] == "W" for r in rows)
            scenes[name] = details
        tasks = [s for name, s in scenes.items() if name not in ("idle", "cancel")]
        timings = {key: dict(p50=percentile(units, key, .50), p95=percentile(units, key, .95))
                   for key in ("request_ms", "prefill_ms", "decode_ms", "lag_ms", "queue_ms")}
        summary["periods"].append(dict(ms=ms, units=len(units), late=sum(r["lag_ms"] > ms for r in units),
                                       audio_tokens_s=sum(r["audio_tokens"] for r in units)*1000/(ms*len(units)),
                                       clicks=sum(r["outcome"] == "click" for r in units),
                                       correct=sum(t["state_ok"] for t in tasks),
                                       completed=sum(t["state_ok"] and t["model_completed"] for t in tasks),
                                       **timings, scenes=scenes))
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    print(json.dumps([report(f) for f in parser.parse_args().folders], indent=2, ensure_ascii=False))
