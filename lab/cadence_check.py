"""Compare the conversation profiles using identical synthetic PCM and images."""
import argparse
import base64
import hashlib
import json
import time
from pathlib import Path

from lab.precision_check import CASES, correct, read
from realtime.link import SPLIT, connect
from realtime.report import timing


def replay(link, profile, packets, out):
    session = None
    for packet in packets:
        if packet["profile"] != "default":
            continue
        if session != packet["session"]:
            session = packet["session"]
            link.start(profile, adaptive=False)
            period = link.block_ms
            size = 32 * period
            if link.rate != 16000 or 1000 % period:
                raise ValueError("Incompatible media duration")
            queue = 0
        audio, image = [base64.b64decode(packet[key]) for key in ("audio", "image")]
        if len(audio) != 32000 or hashlib.sha256(audio + image).hexdigest() != packet["digest"]:
            raise ValueError("Invalid source packet")
        for i in range(0, 32000, size):
            begin = time.monotonic()
            result = link.push(audio[i:i+size], image)
            ms = round(1000 * (time.monotonic()-begin), 2)
            result.update(turn=packet["turn"], ms=ms, block_ms=period,
                          queue_ms=round(queue, 2), digest=packet["digest"])
            print(json.dumps(result), file=out, flush=True)
            queue = max(0, queue + ms - period)


def summary(rows):
    period = rows[0]["block_ms"]
    turns = {}
    for profile, cases in CASES:
        if profile != "default":
            continue
        for name, _, _, targets, _ in cases:
            group = [r for r in rows if r["turn"] == name]
            if not group:
                raise ValueError("Missing turn")
            words = "".join(r["text"] for r in group).strip()
            ends = sum(r["end"] for r in group)
            first = next((round(i*period + r["queue_ms"] + r["ms"])
                          for i, r in enumerate(group, 1) if r["text"].strip()), None)
            turns[name] = dict(text=words, ends=ends, projected_first_ms=first,
                               match=correct(name, words, targets) and ends == int(name != "quiet"))
    return dict(block_ms=period, blocks=len(rows), matches=sum(r["match"] for r in turns.values()),
                ms=timing([r["ms"] for r in rows]), over_budget=sum(r["ms"] > period for r in rows),
                projected_queue_ms=timing([r["queue_ms"] for r in rows]),
                audio_tokens=sum(r["audio_tokens"] for r in rows), turns=turns)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("outdir", type=Path)
    parser.add_argument("--profile", choices=["default", "duplex", "duplex-200", *SPLIT], action="append")
    args = parser.parse_args()
    packets = read(args.media)
    args.outdir.mkdir()
    with connect() as link:
        for mode in args.profile or ("default", "duplex", "duplex-200"):
            path = args.outdir / (mode+".jsonl")
            with path.open("x") as out:
                replay(link, mode, packets, out)
            print(mode, json.dumps(summary(read(path))), flush=True)
