"""Inject synthetic speech during an in-flight reply over the real SSH bridge."""
import argparse
import base64
import json
from pathlib import Path
from time import monotonic, sleep

from lab.precision_check import A, B, correct, frame, read
from realtime.duplex import Activity
from realtime.link import connect


def inputs(media):
    def pcm(name):
        return b"".join(base64.b64decode(r["audio"]) for r in media if r["turn"] == name)
    correction = pcm("correction")
    onset = Activity()
    for i in range(0, len(correction), 640):
        if onset.feed(correction[i:i+640]):
            # Start with exactly three voiced packets. Keep the rest of the request.
            correction = correction[i-1280:]
            return pcm("first")+bytes(96000), correction+bytes(-len(correction)%3200)
    raise ValueError("Missing spoken correction")


def trial(link, profile, question, correction, target=None):
    link.start(profile, adaptive=False)
    assert link.block_ms == 100
    first, second = frame(A), frame(B)
    for i in range(0, len(question), 3200):
        seq = i//3200+1
        if seq == target:
            link.submit(question[i:i+3200])
            sleep(.20)
            link.video(second)
            for offset in range(0, 3200, 640):
                sleep(.02)
                link.sample(correction[offset:offset+640])
            start = monotonic()
            old = link.result()
            settled = round((monotonic()-start)*1000, 2)
            replies = [link.result()]
            for k in range(3200, len(correction), 3200):
                replies.append(link.push(correction[k:k+3200], second))
            words = "".join(r["text"] for r in replies)
            return dict(profile=profile, seq=seq, old=old["text"], decode_ms=old["decode_ms"],
                        revoked=old.get("revoked"), stop_ms=old.get("stop_ms"),
                        settled_ms=old.get("settled_ms"), remaining_wait_ms=settled,
                        followup=words, names_ok=correct("correction", words, [B[-1]]),
                        ends=sum(r["end"] for r in replies))
        row = link.push(question[i:i+3200], first)
        if row["text"]:
            if target:
                raise RuntimeError("The answer moved before the planned interruption")
            return seq
    raise RuntimeError("No baseline answer")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("trace", type=Path)
    parser.add_argument("--profile", action="append", choices=["progressive", "preempt", "flow", "flow-graphs"])
    args = parser.parse_args()
    question, correction = inputs(read(args.media))
    with args.trace.open("x") as out, connect() as link:
        for mode in args.profile or ("progressive", "flow"):
            target = trial(link, mode, question, correction)
            print("Target", mode, target, flush=True)
            result = trial(link, mode, question, correction, target)
            print(json.dumps(result), file=out, flush=True)
            print(result, flush=True)
