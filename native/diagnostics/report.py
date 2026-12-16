"""Summarize raw first-token choices separately from text produced in free runs."""
import json
import math
import sys
from pathlib import Path
from statistics import mean

LISTEN, SPEAK = 151705, 151706
ARMS = ("decoder", "decoder_vision", "decoder_audio", "all_native", "decoder_upstream_100ms")


def load(path):
    rows = [json.loads(line) for line in path.read_text().splitlines()]
    if not rows or not all(math.isfinite(r["speak"]) and math.isfinite(r["listen"]) for r in rows):
        raise ValueError(f"Missing or non-finite logits in {path}")
    return rows


def gap(row):
    return row["speak"] - row["listen"]


def choices(rows):
    listen = sum(r["top"] == LISTEN for r in rows)
    speak = sum(r["top"] == SPEAK for r in rows)
    return dict(listen=listen, speak=speak, other=len(rows)-listen-speak)


def compare(reference, replay):
    if [r["step"] for r in reference] != [r["step"] for r in replay]:
        raise ValueError("Mismatched histories")
    pairs = list(zip(reference, replay))
    return dict(**choices(replay),
                changed=sum(a["top"] != b["top"] for a, b in pairs),
                speak_to_listen=sum(a["top"] == SPEAK and b["top"] == LISTEN for a, b in pairs),
                lost_text_candidates=sum(a["top"] == SPEAK and b["top"] == LISTEN and bool(a["text"].strip())
                                         for a, b in pairs),
                listen_to_speak=sum(a["top"] == LISTEN and b["top"] == SPEAK for a, b in pairs),
                gap_mae=round(mean(abs(gap(a)-gap(b)) for a, b in pairs), 3),
                gap_shift=round(mean(gap(b)-gap(a) for a, b in pairs), 3))


def substitution(reference, baseline, variant):
    """Count changes in either direction when replacing one input to C++."""
    if len(reference) != len(baseline) or len(reference) != len(variant):
        raise ValueError("Incomplete substitution")
    changed = [(a["top"], b["top"], c["top"]) for a, b, c in zip(reference, baseline, variant)
               if b["top"] != c["top"]]
    return dict(switched=len(changed), lost=sum(a == b for a, b, c in changed),
                restored=sum(a == c for a, b, c in changed),
                different_mismatch=sum(a != b and a != c for a, b, c in changed))


def generated(rows):
    return dict(**choices(rows), text_blocks=sum(bool(r["text"].strip()) for r in rows),
                speak_without_text=sum(r["top"] == SPEAK and not r["text"].strip() for r in rows))


def study(directory, period):
    reference, free, arms, scenes = [], [], [[] for _ in ARMS], {}
    for name in ("search", "channel"):
        prefix = directory/f"{name}-{period}"
        ref = load(prefix.with_suffix(".jsonl"))
        paired = load(Path(f"{prefix}-paired.jsonl"))
        if any(r["arm"] not in range(len(arms)) for r in paired):
            raise ValueError("Unexpected arm")
        groups = [[r for r in paired if r["arm"] == i] for i in range(len(arms))]
        spans = json.loads((directory/"media"/f"{name}.json").read_text())
        steps = list(range(1, spans[-1]["stop"]*500//period+1))
        current = load(directory/f"{name}-free.jsonl") if period == 500 else []
        for rows in [ref, *groups] + ([current] if period == 500 else []):
            if [r["step"] for r in rows] != steps:
                raise ValueError(f"Incomplete or unordered replay for {prefix}")
        info = dict(first_raw_difference=next((a["step"] for a, b in zip(ref, groups[3])
                                               if a["top"] != b["top"]), None))
        info["first_decoder_difference"] = next((a["step"] for a, b in zip(ref, groups[0])
                                                 if a["top"] != b["top"]), None)
        if current:
            info["first_text_difference"] = next((a["step"] for a, b in zip(ref, current)
                                                  if a["text"] != b["text"]), None)
        for label, rows in (("reference", ref), ("free", current)):
            if rows:
                info[label] = {r["step"]: r["text"] for r in rows if r["text"].strip()}
        scenes[name] = info
        reference.extend(ref)
        free.extend(current)
        for arm, rows in zip(arms, groups):
            arm.extend(rows)
    report = dict(steps=len(reference), reference=generated(reference),
                  paired={key: compare(reference, rows) for key, rows in zip(ARMS, arms)},
                  scenes=scenes)
    report["substitutions"] = {
        label: substitution(reference, arms[base], arms[variant])
        for label, base, variant in (("vision", 0, 1), ("audio", 0, 2),
                                     ("audio_cadence", 0, 4), ("audio_at_100ms", 4, 2))
    }
    report["audio_100ms"] = dict(
        upstream_cadence_changes=sum(a["top"] != b["top"] for a, b in zip(arms[0], arms[4])),
        mean_relative_l2_vs_long=round(mean(r["audio_l2"] for r in arms[4]), 5),
        changed=sum(a["top"] != b["top"] for a, b in zip(arms[2], arms[4])),
        gap_mae=round(mean(abs(gap(a)-gap(b)) for a, b in zip(arms[2], arms[4])), 3),
        mean_relative_l2=round(mean(r["short_l2"] for r in arms[4]), 5))
    if free:
        report["free"] = generated(free)
    return report


if __name__ == "__main__":
    print(json.dumps({ms: study(Path(sys.argv[1]), ms) for ms in (500, 1000)}, indent=2))
