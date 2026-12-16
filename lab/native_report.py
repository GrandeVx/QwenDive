"""Generate fictional motion inputs and score the isolated GB10 native probe."""
import argparse
import base64
import hashlib
import json
from pathlib import Path

from lab.precision_check import A, correct, frame, read, score
from realtime.duplex import Activity
from realtime.link import OBSERVATION
from realtime.report import timing


def screens(path):
    with path.open("x") as out:
        for i in range(80):
            print(base64.b64encode(frame(A, i)).decode(), file=out)


def motion(packets, trace):
    rows = trace["rows"]
    if ([p["turn"] for p in packets] != ["quiet"]*4 + ["first"]*7 + ["followup"]*5
            or [r["seq"] for r in rows] != list(range(1, 161))):
        raise ValueError("Missing or reordered motion input")
    detector = Activity()
    ends = {}
    for n, packet in enumerate(packets):
        pcm = base64.b64decode(packet["audio"], validate=True)
        if len(pcm) != 32000:
            raise ValueError("Expected one second of PCM per source packet")
        for i in range(0, len(pcm), 640):
            detector.feed(pcm[i:i+640])
            if not detector.quiet:
                ends[packet["turn"]] = n*1000 + i//32 + 20
    profile = trace.get("profile")
    period = 2 if profile == "fast" else 5
    committed = []
    for r in rows:
        seq = r["seq"]
        if (r["frame"] != (seq+1)//2 or r["audio_tokens"] != 1
                or r["unit_closed"] != (seq % period == 0 or (profile=="responsive" and bool(r.get("release"))))):
            raise ValueError("Incorrect input cadence")
        if r["unit_closed"]:
            if r["committed_frame"] != r["frame"]:
                raise ValueError("Unexpected frame at unit boundary")
            if profile in OBSERVATION:
                last = committed[-1] if committed else 0
                expected = list(range(last+1, r["frame"]+1)) or [r["frame"]]
                if r.get("observed_frames") != expected:
                    raise ValueError("Missing or reordered intermediate frame")
                committed.extend(expected)
            else:
                committed.append(r["frame"])
    turns = {}
    for name, targets in (("quiet", []), ("first", [A[0]]), ("followup", [A[2]])):
        part = [r for r in rows if packets[(r["seq"]-1)//10]["turn"] == name]
        text = "".join(r["text"] for r in part).strip()
        count = sum(r["end"] for r in part)
        first = next((r["arrival_ms"] for r in part if r["text"].strip()), None)
        turns[name] = dict(text=text, ends=count, match=correct(name, text, targets) and count==int(bool(targets)),
                           first_text_ms=round(first-ends[name], 2) if first is not None and name in ends else None)
        if profile in OBSERVATION:
            provisional = next((r["first_preview_ms"] for r in part if r.get("first_preview_ms") is not None and r["text"].strip() and not r.get("revoked")), None)
            turns[name]["preview_ms"] = (round(provisional-ends[name], 2)
                                          if provisional is not None and name in ends else None)
            turns[name]["exact"] = text.strip().rstrip(".").lower() == " ".join(targets).lower() and count==int(bool(targets))
    return dict(turns=turns, updates=len(rows), observations=len(set(committed)),
                native_calls=trace.get("native_calls"), max_input_lag_ms=trace.get("max_input_lag_ms"),
                delay_ms=timing([round(r["arrival_ms"]-100*r["seq"], 2) for r in rows]),
                decode_ms=timing([r["decode_ms"] for r in rows if r["text"].strip()]))


def matched_decode(reference, trial):
    """Same text, same turn state and same output work on this packet only."""
    keys = ("digest", "text", "listen", "end", "output_tokens", "forwards")
    pairs = [(r, t) for r, t in zip(reference, trial)
             if r["text"].strip() and all(r[k] == t[k] for k in keys)]
    return dict(packets=len(pairs), reference_ms=timing([r["decode_ms"] for r, _ in pairs]),
                candidate_ms=timing([t["decode_ms"] for _, t in pairs]))


def report(path):
    info = json.loads((path/"info.json").read_text())
    if set(info["runs"]) != {"torch_bf16","cuda_bf16","cuda_w8","torch_mlp8","torch_bf16_repeat"}:
        raise ValueError("Incomplete native benchmark")
    media = read(path/"media.jsonl")
    info["media_digest"] = hashlib.sha256("".join(p["digest"] for p in media).encode()).hexdigest()
    info["screens_digest"] = hashlib.sha256((path/"screens.txt").read_bytes()).hexdigest()
    baseline = read(path/"torch_bf16.jsonl")
    for label, item in info["runs"].items():
        rows = read(path/(label+".jsonl"))
        if any(r["mode"] != label.removesuffix("_repeat") for r in rows):
            raise ValueError("Unexpected mode")
        item.update(score(media, rows))
        item["native_calls"] = sum(r["native_calls"] for r in rows)
        item["matched_decode"] = matched_decode(baseline, rows)
        item["changed_packets"] = [i for i,(r,b) in enumerate(zip(rows,baseline), 1)
                                   if any(r[k] != b[k] for k in ("text","listen","end"))]
        if label != "torch_mlp8":
            trace = json.loads((path/f"live-{label}.json").read_text())
            if trace["mode"] != rows[0]["mode"]:
                raise ValueError("Motion mode mismatch")
            item["motion"] = motion(media[:16], trace)
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screens", action="store_true")
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.screens:
        screens(args.path)
    else:
        print(json.dumps(report(args.path), indent=2))
