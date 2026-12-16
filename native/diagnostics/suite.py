"""Rescore the development fixtures offline. No model, network or Mac capture."""
import argparse
import json
from pathlib import Path

from lab.density_report import summarize
from native.diagnostics import n1, n2
from native.diagnostics.report import study

RESULTS = Path("results")


def ordered(steps, start, stop):
    return (all(type(i) is int and start <= i < stop for i in steps)
            and steps == sorted(set(steps)))


def dialogue(data):
    """Measure response structure only. Correctness requires a separate judgement."""
    controls = data["controls"]
    if not ordered(controls, 1, 173) or data["free_steps"] != 172-len(controls):
        raise ValueError("Invalid control mask")
    for key in ("native_drops", "reference_drops"):
        if not ordered(data[key], 2, 173):
            raise ValueError("Invalid cache steps")
    first = min(data["native_drops"]+data["reference_drops"], default=173)
    for key in ("listen", "end", "text"):
        diff = data["differences"][key]
        if not ordered(diff, 1, 173) or set(controls).intersection(diff):
            raise ValueError("Invalid free decisions")
        for group, interval in (("before_first_drop", range(1, first)),
                                ("from_first_drop", range(first, 173))):
            counts = data[group]
            free = len(interval)-sum(i in interval for i in controls)
            same = free-sum(i in interval for i in diff)
            if counts["free"] != free:
                raise ValueError("Invalid interval size")
            if key == "text":
                exact, both, either = (counts[k] for k in ("exact_fragment", "both_text", "either_text"))
                if not 0 <= exact <= both <= either <= free or either-exact != free-same:
                    raise ValueError("Inconsistent text counts")
            elif counts["same_"+key] != same:
                raise ValueError("Inconsistent decision counts")

    def complete(answer):
        fragments, ends = answer["fragments"], answer["ends"]
        if not ordered(fragments, 0, 9) or not ordered(ends, 0, 9) or bool(answer["text"]) != bool(fragments):
            raise ValueError("Invalid question window")
        return bool(answer["text"].strip()) and len(ends) == 1 and fragments[-1] <= ends[0]

    starts = [5+cycle+9*q for cycle in (0, 86) for q in range(9)]
    questions = data["questions"]
    if [q["first_step"] for q in questions] != starts:
        raise ValueError("Incomplete or reordered questions")
    labels = {(True, True): "both", (True, False): "reference_only",
              (False, True): "native_only", (False, False): "neither"}
    outcomes = {key: [] for key in labels.values()}
    for q in questions:
        ref, native = complete(q["reference"]), complete(q["native"])
        outcomes[labels[ref, native]].append(q["first_step"])
    both = len(outcomes["both"])
    baseline = both+len(outcomes["reference_only"])
    return dict(windows=len(starts), completed_windows=outcomes, free_steps=data["free_steps"],
                completion_retention=both/baseline if baseline else None,
                first_cache_drop=None if first == 173 else first,
                before=data["before_first_drop"], after=data["from_first_drop"])


def evaluate(logits, conversation, density, fixed=None, tokens=None):
    numerical, perception = {}, {}
    for period in (500, 1000):
        result = study(logits, period)
        if result["steps"]*period != 37000:
            raise ValueError("Expected 37 seconds across two fixed histories")
        decoder = result["paired"]["decoder"]
        numerical[period] = dict(steps=result["steps"], changed=decoder["changed"],
                                 gap_mae=decoder["gap_mae"],
                                 first={k: v["first_decoder_difference"] for k, v in result["scenes"].items()})
        perception[period] = result["substitutions"]

    groups = json.loads(density.read_text())
    scores = list(summarize(row for group in groups for row in group["observations"]))
    if [(s["width"], s["tokens"]) for s in scores] != [(1280,256), (2560,64), (2560,256),
                                                       (2560,448), (2560,1024)]:
        raise ValueError("Unexpected density profiles")
    points = {k: sum(s[k] for s in scores) for k in ("trials", "exact", "read", "points", "hits")}
    sources = dict(logits=str(logits), dialogue=str(conversation), density=str(density))
    comparison = json.loads(conversation.read_text())
    missing = ["hidden_recall", "paired_action_effects"]
    long_run = None
    if fixed is not None:
        trace = json.loads(fixed.read_text())
        n1.check_pair(trace, comparison)
        long_run = n1.summary(trace["rows"])
        sources["n1"] = str(fixed)
    else:
        missing.insert(0, "fixed_history_across_eviction")
    token_run = None
    if tokens is None:
        missing.insert(0, "complete_generation")
    elif fixed is None:
        raise ValueError("N2 requires the corresponding N1 trace")
    else:
        token_run = n2.summary(json.loads(tokens.read_text()), trace)
        for label in n2.MODES:
            token_run[label].pop("windows")
        sources["n2"] = str(tokens)
    return dict(suite="venus-development-v1", sources=sources, fixed_history=long_run, tokens=token_run,
                numerical_ms=numerical, substitutions_ms=perception,
                visible_dialogue=dialogue(comparison),
                density_follow_up=points, unmeasured=missing)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--logits", type=Path, default=RESULTS/"logits")
    parser.add_argument("--dialogue", type=Path, default=RESULTS/"fidelity.json")
    parser.add_argument("--density", type=Path, default=RESULTS/"density.json")
    parser.add_argument("--n1", type=Path, help="Fixed history from the same dialogue input")
    parser.add_argument("--n2", type=Path, help="Full-token replay paired with N1")
    args = parser.parse_args()
    if args.n1 is None and args.dialogue == RESULTS/"fidelity.json":
        args.n1 = RESULTS/"n1.json"
        if args.n2 is None:
            args.n2 = RESULTS/"n2.json"
    print(json.dumps(evaluate(args.logits, args.dialogue, args.density, args.n1, args.n2), indent=2, allow_nan=False))
