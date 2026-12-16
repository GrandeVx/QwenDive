"""Export the native worker's selected inputs for paired Venus replay."""
import argparse
import hashlib
import json
import os
from pathlib import Path

from native.diagnostics.long_dialogue import replay, soundtrack
from native.diagnostics.sync import summarize
from realtime.link import connect


def capture(directory, media):
    samples = soundtrack(media, "quiet")
    cycle = samples + bytes(-len(samples) % 32000)
    if len(cycle) != 86*32000:
        raise ValueError("Expected 86 seconds of synthetic audio")
    inputs = directory/"input"
    inputs.mkdir(parents=True)
    (inputs/"audio.pcm").write_bytes(cycle*2)
    frames = {}
    os.environ.update(QWENDIVE_NATIVE="1", QWENDIVE_SYNC="1")
    with connect(dialogue_ms=1000) as link:
        rows = replay(link, samples, 10, cycles=2, frames=frames)
    (directory/"trace.json").write_text(json.dumps(rows))
    summarize(rows, True, 10)
    closed = [r for r in rows if r["unit_closed"]]
    if len(closed) != 172:
        raise ValueError("Missing complete units")
    for step, row in enumerate(closed, 1):
        key, = row["observed_frames"]
        (inputs/f"{step}.png").write_bytes(frames[key])
    forced = [bool(r["forced_listen"] or r["revoked"]) for r in closed]
    (inputs/"forced.json").write_text(json.dumps(forced))


def compare(rows, reference):
    summarize(rows, True, 10)
    native = [r for r in rows if r["unit_closed"]]
    if len(native) != 172 or [r["step"] for r in reference] != list(range(1, 173)):
        raise ValueError("Expected two complete cycles in order")
    pairs = list(zip(native, reference))
    controls = []
    for i, (n, b) in enumerate(pairs, 1):
        if n["forced_listen"] or n["revoked"]:
            if n["discard"] == "timeout" or not all(r["listen"] and not r["text"] and not r["end"] for r in (n, b)):
                raise ValueError(f"Unmatched control at {i}")
            controls.append(i)

    def differences(key):
        return [i for i, (n, b) in enumerate(pairs, 1) if i not in controls and n[key] != b[key]]

    def answer(items):
        return dict(text="".join(r["text"] for r in items),
                    fragments=[i for i, r in enumerate(items) if r["text"]],
                    ends=[i for i, r in enumerate(items) if r["end"]])

    def drops(items):
        return [i for i in range(2, len(items)+1)
                if items[i-1]["context_tokens"] < items[i-2]["context_tokens"]]

    def agreement(steps):
        free = [(n, b) for i, (n, b) in enumerate(pairs, 1) if i in steps and i not in controls]
        active = [(n, b) for n, b in free if n["text"] or b["text"]]
        return dict(free=len(free), same_listen=sum(n["listen"] == b["listen"] for n, b in free),
                    same_end=sum(n["end"] == b["end"] for n, b in free),
                    either_text=len(active), both_text=sum(bool(n["text"] and b["text"]) for n, b in active),
                    exact_fragment=sum(n["text"] == b["text"] for n, b in active))

    boundary = min(drops(native) + drops(reference), default=173)
    questions = []
    for cycle in (0, 86):
        for start in range(cycle+4, cycle+85, 9):
            questions.append(dict(first_step=start+1, native=answer(native[start:start+9]),
                                  reference=answer(reference[start:start+9])))
    return dict(controls=controls, free_steps=len(native)-len(controls),
                differences={key: differences(key) for key in ("listen", "end", "text")},
                native_drops=drops(native), reference_drops=drops(reference),
                before_first_drop=agreement(range(1, boundary)), from_first_drop=agreement(range(boundary, 173)),
                questions=questions)


def report(directory):
    rows = json.loads((directory/"trace.json").read_text())
    reference = [json.loads(s) for s in (directory/"reference.jsonl").read_text().splitlines()]
    result = compare(rows, reference)
    inputs = directory/"input"
    digest = hashlib.sha256()
    for name in ["audio.pcm", "forced.json"] + [f"{i}.png" for i in range(1, 173)]:
        digest.update((inputs/name).read_bytes())
    result["input_sha256"] = digest.hexdigest()
    (directory/"comparison.json").write_text(json.dumps(result, indent=2)+"\n")
    print(json.dumps({k: v for k, v in result.items() if k != "questions"}))
    for q in result["questions"]:
        print(q["first_step"], repr(q["native"]["text"]), repr(q["reference"]["text"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--media", type=Path, help="Record native inputs instead of comparing saved runs")
    args = parser.parse_args()
    if args.media:
        capture(args.directory, args.media)
    else:
        report(args.directory)
