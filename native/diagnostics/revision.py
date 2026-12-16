"""Synthetic speech revision replay. No microphone, desktop capture or execution."""
import json
import math
import subprocess
import sys
import time
from pathlib import Path
from statistics import mean

from native.diagnostics.report import compare, load
from realtime.link import NativeLink


def validate(r, seq, window):
    expected = min(window, (seq-1)%5+1)
    if (r["seq"] != seq or r["audio_window_blocks"] != expected or r["audio_tokens"] != 1
            or r["unit_closed"] != (seq%5 == 0) or not r["autonomous"]
            or r["forced_listen"] or r["revoked"] or not math.isfinite(r["audio_ms"])):
        raise ValueError(f"Invalid step {seq} for window {window}")


def run(window):
    with subprocess.Popen(["/out/qwendive", "--audio-window", str(window)],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        try:
            link = NativeLink(proc)
            for name in ("search", "channel"):
                link.start("actions")
                link.video(Path(f"/work/media/{name}.png").read_bytes())
                pcm = Path(f"/work/media/{name}.pcm").read_bytes()
                with Path(f"/out/{name}-worker-{window}.jsonl").open("w") as log:
                    for i in range(0, len(pcm), 3200):
                        start = time.monotonic()
                        link.submit(pcm[i:i+3200])
                        r = link.result()
                        r["roundtrip_ms"] = round((time.monotonic()-start)*1000, 3)
                        validate(r, i//3200+1, window)
                        print(json.dumps(r), file=log)
                        if r["text"]:
                            print(window, name, r["seq"], repr(r["text"]), flush=True)
        finally:
            proc.stdin.close()
    if proc.returncode:
        raise RuntimeError(f"Worker exited with {proc.returncode}")


def percentiles(values):
    values = sorted(values)
    return [round(values[math.ceil(q*len(values))-1], 3) for q in (.5, .95)]


def validate_context(rows, window):
    # One static frame, one unit start, image boundaries, five audio tokens,
    # decoded IDs (including the chunk terminator), and one unit end.
    previous = rows[0]["context_tokens"]
    for seq, row in enumerate(rows, 1):
        validate(row, seq, window)
        growth = 73+row["output_tokens"] if row["unit_closed"] else 0
        if row["context_tokens"] != previous+growth or row["evicted_tokens"]:
            raise ValueError(f"Unexpected context growth at step {seq}")
        previous = row["context_tokens"]


def report(directory, window):
    errors, worker, output = [], [], {}
    for name in ("search", "channel"):
        def read(kind):
            return [json.loads(row) for row in (directory/f"{name}-{kind}-{window}.jsonl").read_text().splitlines()]
        audio, rows = read("audio"), read("worker")
        steps = json.loads((directory/"media"/f"{name}.json").read_text())[-1]["stop"]
        if len(rows) != steps*5 or [r["step"] for r in audio] != list(range(1, steps+1)):
            raise ValueError(f"Incomplete replay for {name}")
        validate_context(rows, window)
        if any(not math.isfinite(r["relative_l2"]) or r["relative_l2"] < 0 for r in audio):
            raise ValueError("Invalid feature comparison")
        output[name] = {r["seq"]//5: r["text"] for r in rows if r["text"]}
        errors.extend(r["relative_l2"] for r in audio)
        worker.extend(rows)
    closed = [r for r in worker if r["unit_closed"]]
    return dict(blocks=len(worker), relative_l2=round(mean(errors), 5),
                encoder_ms=percentiles(r["audio_ms"] for r in worker),
                close_encoder_ms=percentiles(r["audio_ms"] for r in closed),
                close_roundtrip_ms=percentiles(r["roundtrip_ms"] for r in closed),
                text_blocks=sum(bool(r["text"].strip()) for r in closed), output=output)


def summarize(directory):
    reference, revised = [], []
    for name in ("search", "channel"):
        ref = load(directory/f"{name}-500.jsonl")
        trial = load(directory/f"{name}-500-revised.jsonl")
        spans = json.loads((directory/"media"/f"{name}.json").read_text())
        if ([r["step"] for r in ref] != list(range(1, spans[-1]["stop"]+1))
                or [r["step"] for r in ref] != [r["step"] for r in trial]):
            raise ValueError(f"Incomplete paired replay for {name}")
        reference.extend(ref)
        revised.extend(trial)
    return dict(paired=compare(reference, revised),
                windows={window: report(directory, window) for window in (1, 3, 5)})


if __name__ == "__main__":
    if len(sys.argv) == 1:
        for window in (1, 3, 5):
            run(window)
    else:
        print(json.dumps(summarize(Path(sys.argv[1])), indent=2))
