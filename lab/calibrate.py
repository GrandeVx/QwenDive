"""Fit an offline C acceptance gate. Conditional token scores are not calibrated probabilities."""

import argparse
import json
import math
import re

SPLITS = ("calibration", "holdout")
TOKENS = ("C", "W", "?")
P_GRID = (0, .5, .75, .9, .95, .99, .995, .999)
MASS_GRID = (0, .1, .5, .9, .99)
RAW = (0, 0)


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def score(logprobs):
    if (not isinstance(logprobs, dict) or set(logprobs) != set(TOKENS)
            or not all(finite(v) and v <= 0 for v in logprobs.values())):
        raise ValueError("invalid logprobs")
    peak = max(logprobs.values())
    weights = [math.exp(logprobs[t] - peak) for t in TOKENS]
    total = sum(weights)
    mass = math.exp(peak) * total
    if mass > 1 + 1e-6:
        raise ValueError("token mass exceeds one")
    c, w, unsure = (v / total for v in weights)
    return dict(p_C=c, p_W=w, p_uncertain=unsure, margin=c - max(w, unsure), mass=mass)


def load(lines):
    splits = {name: [] for name in SPLITS}
    ids, hashes = set(), set()
    for number, line in enumerate(lines, 1):
        try:
            row = json.loads(line)
            if not isinstance(row, dict) or row.get("error"):
                raise ValueError("invalid or failed request")
            for key in ("case_id", "variant", "label", "image_hash"):
                if not isinstance(row[key], str) or not row[key].strip():
                    raise ValueError(f"invalid {key}")
            split, case, digest = row["split"], row["case_id"], row["image_hash"].lower()
            if split not in SPLITS or row["expected"] not in ("C", "W") or row["reply"] not in TOKENS:
                raise ValueError("invalid split, expected or reply")
            if case in ids or not re.fullmatch("[0-9a-f]{64}", digest) or digest in hashes:
                raise ValueError("duplicate case_id, invalid or shared image_hash")
            ids.add(case)
            hashes.add(digest)
            cached = row["cached_tokens"]
            if type(row["seed"]) is not int or type(cached) is not int or cached < 0:
                raise ValueError("invalid seed or cached_tokens")
            if not finite(row["wall_ms"]) or row["wall_ms"] < 0:
                raise ValueError("invalid wall_ms")
            row.update(score(row["logprobs"]))
            splits[split].append(row)
        except (KeyError, OverflowError, ValueError) as exc:
            raise ValueError(f"line {number}: {exc}") from exc
    for name, rows in splits.items():
        if {r["expected"] for r in rows} != {"C", "W"}:
            raise ValueError(f"{name} requires both classes")
    return splits


def decision(row, gate):
    if row["reply"] == "W":
        return "W"
    if row["reply"] == "C" and gate and row["p_C"] >= gate[0] and row["mass"] >= gate[1]:
        return "C"
    return "VERIFY"


def fit(rows):
    negatives = sum(r["expected"] == "W" for r in rows)
    best, selected = (0, 0, 0, 0, 0), None  # reject all when no TP is attainable
    for p in P_GRID:
        for mass in MASS_GRID:
            accepted = [r for r in rows if decision(r, (p, mass)) == "C"]
            tp = sum(r["expected"] == "C" for r in accepted)
            fp = len(accepted) - tp
            rank = (tp, -fp, -(bool(p) + bool(mass)), -p, -mass)
            if fp * 200 <= negatives and rank > best:
                best, selected = rank, (p, mass)
    return selected


def percentiles(values, points=(5, 50, 95)):
    values = sorted(values)
    return {f"p{p}": values[math.ceil(len(values) * p / 100) - 1] if values else None
            for p in points}


def wilson_upper(fp, n):
    z = 1.6448536269514722  # one-sided 95%
    p = fp / n
    return (p + z*z/(2*n) + z*math.sqrt((p*(1-p) + z*z/(4*n))/n)) / (1 + z*z/n)


def summarize(rows, gate):
    hits = {"C": [], "W": []}
    variants = {}
    verify = negatives = 0
    for row in rows:
        result = decision(row, gate)
        verify += result == "VERIFY"
        if result == "C":
            hits[row["expected"]].append(row)
        if row["expected"] == "W":
            negatives += 1
            counts = variants.setdefault(row["variant"], dict(n=0, fp=0, verify=0))
            counts["n"] += 1
            counts["fp"] += result == "C"
            counts["verify"] += result == "VERIFY"
    tp, fp = len(hits["C"]), len(hits["W"])
    positives = len(rows) - negatives

    def distributions(group):
        return {key: percentiles(r[key] for r in group)
                for key in ("p_C", "p_W", "p_uncertain", "margin", "mass")}

    return dict(positives=positives, negatives=negatives, tp=tp, fp=fp, verify=verify,
                recall=tp / positives, fpr=fp / negatives, fpr_wilson_upper_95=wilson_upper(fp, negatives),
                negatives_by_variant=variants, true_C=distributions(hits["C"]), false_C=distributions(hits["W"]))


def report(lines, sizes=None):
    splits = load(lines)
    if sizes:
        for split, size in zip(SPLITS, sizes):
            rows = splits[split]
            if len(rows) != size or sum(r["expected"] == "C" for r in rows) * 2 != size:
                raise ValueError(f"{split} requires {size} balanced scenes, got {len(rows)} rows")
    gate = fit(splits["calibration"])
    output = dict(selected_thresholds=dict(reject_all=gate is None,
                                          min_p_C=gate and gate[0], min_mass=gate and gate[1]))
    for name, rows in splits.items():
        # Fixed comparison points, never used to select the gate on holdout data.
        sweep = []
        for threshold in (.90, .95, .97, .99, .999, .9999, .99999, .999999):
            sample = summarize(rows, (threshold, 0))
            sweep.append(dict(min_p_C=threshold, tp=sample["tp"], fp=sample["fp"], verify=sample["verify"]))
        output[name] = dict(raw=summarize(rows, RAW), gated=summarize(rows, gate),
                            conditional_sweep=sweep, uncertain=sum(r["reply"] == "?" for r in rows),
                            wall_ms=percentiles((r["wall_ms"] for r in rows), (50, 95)),
                            reused=sum(r["cached_tokens"] > 0 for r in rows))
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input")
    parser.add_argument("--calibration", type=int, default=400)
    parser.add_argument("--holdout", type=int, default=600)
    args = parser.parse_args(argv)
    try:
        with open(args.input, encoding="utf-8") as lines:
            print(json.dumps(report(lines, (args.calibration, args.holdout)), allow_nan=False, indent=2))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
