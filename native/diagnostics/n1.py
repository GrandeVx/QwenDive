"""Compare raw decision logits along one fixed, upstream-generated history."""
import argparse
import hashlib
import json
import math
from pathlib import Path
from statistics import mean

STEPS = 172
VOCAB = 151752
LISTEN, SPEAK = 151705, 151706


def digest(paths):
    h = hashlib.sha256()
    for path in paths:
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024*1024), b""):
                h.update(chunk)
    return h.hexdigest()


def export(directory, inputs):
    # Only the existing Spark container needs numpy. Raw tensors stay there.
    import numpy as np

    def scores(name):
        values = np.fromfile(directory/f"{name}.f32", dtype="<f4").reshape(STEPS, VOCAB)
        if not np.isfinite(values).all():
            raise ValueError(f"Non-finite {name} logits")
        return values

    def inspect(x):
        top = int(x.argmax())
        value = float(x[top])
        x[top] = -np.inf
        runner = int(x.argmax())
        x[top] = value
        return dict(top=top, score=value, second=runner, second_score=float(x[runner]),
                    gap=float(x[SPEAK]-x[LISTEN]))

    def logp(x):
        shifted = x.astype(np.float64)-x.max()
        return shifted-np.log(np.exp(shifted).sum())

    reference, native = scores("reference"), scores("native")
    rows = []
    for line in (directory/"reference.jsonl").read_text().splitlines():
        r = json.loads(line)
        a, b = reference[len(rows)], native[len(rows)]
        p, q = logp(a), logp(b)
        kl = float(np.exp(p) @ (p-q))
        rows.append(dict(step=r["step"], forced=r["forced"], ids=r["ids"], start=r["start"],
                         drop=r["drop"], end=r["context_tokens"], retained=r["retained"],
                         reference=inspect(a), native=inspect(b), kl=round(kl, 8)))
    summary(rows)
    names = ["audio.pcm", "forced.json"] + [f"{i}.png" for i in range(1, STEPS+1)]
    return dict(input_sha256=digest(inputs/name for name in names),
                history_sha256=digest([directory/"history.bin"]), rows=rows)


def metrics(rows):
    changed = [r for r in rows if r["reference"]["top"] != r["native"]["top"]]
    return dict(steps=len(rows), changed=len(changed), first=changed[0]["step"] if changed else None,
                gap_mae=round(mean(abs(r["native"]["gap"]-r["reference"]["gap"]) for r in rows), 5),
                kl=round(mean(r["kl"] for r in rows), 6))


def check_pair(trace, comparison):
    rows = trace["rows"]
    if (trace["input_sha256"] != comparison["input_sha256"]
            or [r["step"] for r in rows if r["forced"]] != comparison["controls"]
            or [r["step"] for r in rows if r["drop"]] != comparison["reference_drops"]):
        raise ValueError("Different media, forced steps or reference cache history")


def summary(rows):
    if len(rows) != STEPS:
        raise ValueError("Incomplete fixed history")
    pos, lengths, drops = 8, [], []
    for i, r in enumerate(rows, 1):
        ids = r["ids"]
        if (r["step"] != i or r["start"] != pos or type(r["forced"]) is not bool
                or not 2 <= len(ids) <= 17 or ids[-1] != 151684
                or any(type(t) is not int or not 0 <= t < VOCAB for t in ids)):
            raise ValueError(f"Invalid history at step {i}")
        lengths.append(77+len(ids))
        pos += lengths[-1]
        drop = 0
        if pos > 8000:
            while pos-drop > 6500:
                drop += lengths.pop(0)
            drops.append(i)
        pos -= drop
        if (drop, pos, len(lengths)) != (r["drop"], r["end"], r["retained"]):
            raise ValueError(f"Unexpected cache span at step {i}")
        for key in ("native", "reference"):
            s = r[key]
            if (not all(math.isfinite(x) for x in (s["score"], s["second_score"], s["gap"], r["kl"]))
                    or r["kl"] < 0 or s["score"] < s["second_score"] or s["top"] == s["second"]
                    or not 0 <= s["top"] < VOCAB or not 0 <= s["second"] < VOCAB):
                raise ValueError(f"Invalid logits at step {i}")
    if len(drops) < 2 or drops[-1]+5 > len(rows) or all(r["forced"] for r in rows):
        raise ValueError("Need multiple complete eviction windows")
    # Eviction follows the logits at i. The next prefill is the first affected.
    pre = [r for i in drops for r in rows[i-5:i]]
    post = [r for i in drops for r in rows[i:i+5]]
    forced_speak = {key: [r["step"] for r in rows if r["forced"] and r[key]["top"] == SPEAK]
                    for key in ("reference", "native")}
    return dict(all=metrics(rows), unforced=metrics([r for r in rows if not r["forced"]]),
                forced_raw_speak=forced_speak, peak_kl_step=max(rows, key=lambda r: r["kl"])["step"],
                first_segment=metrics(rows[:drops[0]]), after_first=metrics(rows[drops[0]:]),
                last_segment=metrics(rows[drops[-1]:]), before_five=metrics(pre), after_five=metrics(post),
                drops={i: dict(tokens=rows[i-1]["drop"], before=metrics(rows[i-5:i]),
                               after=metrics(rows[i:i+5])) for i in drops})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--export", action="store_true", help="Reduce raw Spark tensors before scoring")
    parser.add_argument("--comparison", type=Path, help="Check the paired free run")
    args = parser.parse_args()
    if args.export:
        trace = export(Path("/out"), Path("/work/input"))
        with args.file.open("w") as out:
            print('{"input_sha256": "'+trace["input_sha256"]+'",', file=out)
            print(' "history_sha256": "'+trace["history_sha256"]+'", "rows": [', file=out)
            print(",\n".join(json.dumps(r, separators=(",", ":"), allow_nan=False)
                             for r in trace["rows"]), file=out)
            print("]}", file=out)
    else:
        trace = json.loads(args.file.read_text())
    if args.comparison:
        check_pair(trace, json.loads(args.comparison.read_text()))
    print(json.dumps(summary(trace["rows"]), indent=2))
