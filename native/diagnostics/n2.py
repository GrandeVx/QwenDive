"""Score token decisions on the N1 trajectory and independent C++ generation."""
import argparse
import json
from pathlib import Path

MODES = ("free", "visible", "restore")


def reference_check(directory, policy, rows):
    """Check policy against upstream decisions before loading the native weights."""
    import numpy as np
    import torch

    torch.set_num_threads(2)
    vocab = [bytes.fromhex(s).decode() for s in Path("/engine/vocab").read_text().splitlines()]
    choices = [json.loads(line) for line in (directory/"choices.jsonl").read_text().splitlines()]
    expected = [(i, j) for i, r in enumerate(rows, 1) if not r["forced"]
                for j in range(min(15, len(r["ids"])-1))]
    if len(rows) != 172 or [(c["step"], c["index"]) for c in choices] != expected:
        raise ValueError("Incomplete BF16 decisions")
    raw_scores = np.fromfile(directory/"choices.f32", dtype="<f4").reshape(len(choices), 151752)
    if not np.isfinite(raw_scores).all():
        raise ValueError("Non-finite BF16 scores")
    changes, different, visible = [], [], []
    for c, values in zip(choices, raw_scores):
        i, j = c["step"], c["index"]
        token = rows[i-1]["ids"][j]
        logits = torch.from_numpy(values).to(torch.bfloat16)
        raw = int(logits.argmax())

        def choose(recent):
            if raw == policy["chunk"]:
                return raw
            x = logits.clone()
            x[policy["banned"]] = -torch.inf
            x[recent] /= 1.05
            return int(x.argmax())

        selected = choose(c["recent"])
        committed = policy["bos"] if c["open_turn"] and selected == policy["listen"] else selected
        if selected != c["selected"] or token != committed:
            raise ValueError(f"Unmatched BF16 decision {i}/{j}")
        if raw != selected:
            changes.append([i, j, raw, selected, vocab[raw], vocab[selected]])
        if choose(sorted(set(visible[-512:]))) != selected:
            different.append([i, j])
        if vocab[token]:
            visible.append(token)
    return dict(choices=len(choices), policy_changes=changes, visible_only_changes=different)


def prepare(directory):
    policy = json.loads((directory/"policy.json").read_text())
    rows = [json.loads(line) for line in (directory/"reference.jsonl").read_text().splitlines()]
    if (policy["chunk"], policy["listen"], policy["bos"]) != (151718, 151705, 151703):
        raise ValueError("Unexpected Venus policy")
    result = reference_check(directory, policy, rows)
    (directory/"policy-check.json").write_text(json.dumps(result, indent=2)+"\n")
    with (directory/"policy.txt").open("w") as out:
        for group in (policy["banned"], policy["special"]):
            print(len(group), *group, file=out)
        print(*(int(r["forced"]) for r in rows), file=out)


def export(directory, trace):
    vocab = [bytes.fromhex(s).decode() for s in Path("/engine/vocab").read_text().splitlines()]
    def text(ids):
        return "".join(vocab[t] for t in ids)

    ref = [json.loads(line) for line in (directory/"reference.jsonl").read_text().splitlines()]
    choices = [json.loads(line) for line in (directory/"choices.jsonl").read_text().splitlines()]
    pairs = [list(map(int, line.split())) for line in (directory/"pairs.txt").read_text().splitlines()]
    if len(choices) != len(pairs) or len(ref) != 172:
        raise ValueError("Incomplete token replay")
    rows = []
    for r in ref:
        if text(r["ids"]) != r["text"]:
            raise ValueError(f'Cannot reconstruct reference text at {r["step"]}')
        rows.append(dict(step=r["step"], pairs=[], reference=r["text"]))
    for label in MODES:
        runs = (directory/f"{label}.txt").read_text().splitlines()
        if len(runs) != len(rows):
            raise ValueError("Incomplete free run")
        for r, line in zip(rows, runs):
            seq = list(map(int, line.split()))
            r[label] = dict(ids=seq[:-2], drop=seq[-2], end=seq[-1], text=text(seq[:-2]))
    for c, (i, j, opened, raw_a, selected_a, raw_b, selected_b, actual_b) in zip(choices, pairs):
        if (i, j, opened, selected_a) != (c["step"], c["index"], c["open_turn"], c["selected"]):
            raise ValueError(f"Upstream choice mismatch at {i}/{j}")
        rows[i-1]["pairs"].append([raw_a, selected_a, raw_b, selected_b, actual_b])
    return dict(history_sha256=trace["history_sha256"], input_sha256=trace["input_sha256"],
                bf16_policy=json.loads((directory/"policy-check.json").read_text()), rows=rows)


def summary(data, trace):
    if any(data[k] != trace[k] for k in ("input_sha256", "history_sha256")):
        raise ValueError("Mismatched N1 history")
    if len(data["rows"]) != 172 or len(trace["rows"]) != 172:
        raise ValueError("Expected 172 steps")
    changes = []
    raw = selected = decisions = forced = capped = words = word_changes = 0
    for i, (row, ref) in enumerate(zip(data["rows"], trace["rows"]), 1):
        ids = ref["ids"]
        n = 0 if ref["forced"] else min(15, len(ids)-1)
        if i != row["step"] or i != ref["step"] or len(row["pairs"]) != n:
            raise ValueError(f"Missing choices at step {i}")
        forced += int(ref["forced"])
        capped += int(len(ids)==17)
        for j, (a, pa, b, pb, out) in enumerate(row["pairs"]):
            if not all(type(t) is int and 0 <= t < 151752 for t in (a, pa, b, pb, out)):
                raise ValueError("Invalid vocabulary ID")
            if (pa != ids[j] and (pa, ids[j]) != (151705, 151703)
                    or pb != out and (pb, out) != (151705, 151703)):
                raise ValueError(f"Unexpected turn override at {i}/{j}")
            if j == 0 and (a, b) != (ref["reference"]["top"], ref["native"]["top"]):
                raise ValueError(f"N1 first choice changed at {i}")
            decisions += 1
            raw += a != b
            selected += pa != pb
            words += ids[j] < 151643
            if ids[j] != out:
                word_changes += ids[j] < 151643
                changes.append([i, j, ids[j], out])

    if decisions+forced+capped+172 != sum(len(r["ids"]) for r in trace["rows"]):
        raise ValueError("Incomplete token accounting")
    policy = data["bf16_policy"]
    if policy["choices"] != decisions or [c[:4] for c in policy["policy_changes"]] != [
            [r["step"], j, a, pa] for r in data["rows"] for j, (a, pa, *_) in enumerate(r["pairs"]) if a != pa]:
        raise ValueError("BF16 policy audit does not match the recorded choices")
    if changes:
        step, j, expected, alternative = changes[0]
        row = data["rows"][step-1]
        prefix = trace["rows"][step-1]["ids"][:j]
        if (row["free"]["ids"][:j+1] != prefix+[alternative]
                or row["restore"]["ids"][:j+1] != prefix+[expected]
                or any(r[k]["ids"] != ref["ids"] for r, ref in zip(data["rows"][:step-1], trace["rows"])
                       for k in ("free", "restore"))):
            raise ValueError("First divergence or intervention not reproduced")
    return dict(decisions=decisions, forced=forced, capped=capped, raw_changes=raw,
                selected_changes=selected, committed_changes=changes, text_choices=words,
                text_changes=word_changes, reference_chars=sum(len(r["reference"]) for r in data["rows"]),
                **{label: trajectory(data, trace, label) for label in MODES})


def trajectory(data, trace, label):
    position, lengths = 8, []
    free_changes, drops, windows = [], [], []
    for i, (row, ref) in enumerate(zip(data["rows"], trace["rows"]), 1):
        seq = row[label]["ids"]
        if (not 2 <= len(seq) <= 17 or seq[-1] != 151684 or seq[-2] not in (151705, 151718, 151721)
                or not all(type(t) is int and 0 <= t < 151752 for t in seq)
                or ref["forced"] and seq != [151705, 151684]):
            raise ValueError(f"Invalid generated IDs at {i}")
        if seq != ref["ids"]:
            free_changes.append(i)
        lengths.append(77+len(seq))
        position += lengths[-1]
        drop = 0
        if position > 8000:
            while position-drop > 6500:
                drop += lengths.pop(0)
            drops.append(i)
        position -= drop
        if (row[label]["end"], row[label]["drop"]) != (position, drop):
            raise ValueError(f"Unexpected free cache at {i}")

    for start in [5+cycle+9*q for cycle in (0, 86) for q in range(9)]:
        group = data["rows"][start-1:start+8]
        a = "".join(r["reference"] for r in group)
        b = "".join(r[label]["text"] for r in group)
        windows.append(dict(first_step=start, reference=a, native=b,
                            native_ends=sum(r[label]["ids"].count(151717) for r in group)))
    return dict(changed_steps=free_changes, drops=drops,
                tokens=sum(len(r[label]["ids"]) for r in data["rows"]),
                chars=sum(len(r[label]["text"]) for r in data["rows"]),
                same_as_free=all(r[label]["ids"] == r["free"]["ids"] for r in data["rows"]),
                identical_answers=sum(w["reference"] == w["native"] for w in windows),
                one_end=sum(w["native_ends"] == 1 for w in windows), windows=windows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--n1", type=Path, default=Path("results/n1.json"))
    parser.add_argument("--export", action="store_true")
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    if args.prepare:
        prepare(args.file)
    else:
        trace = json.loads(args.n1.read_text())
        if args.export:
            data = export(Path("/out"), trace)
            args.file.write_text(json.dumps(data, separators=(",", ":")).replace('},{"step":', '},\n{"step":')+"\n")
        else:
            data = json.loads(args.file.read_text())
        print(json.dumps(summary(data, trace), indent=2))
