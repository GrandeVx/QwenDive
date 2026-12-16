"""Show one fictional name for 200 ms, then ask about the missing row."""
import argparse
import json
import os
import tempfile
import time
from pathlib import Path

from lab.realtime_check import frame, utterance
from realtime.link import connect


def trial(link, profile, name, pcm):
    blank, card = frame([]), frame([name])
    link.start(profile)
    start = time.monotonic()
    history, parts = [], []
    ends = 0

    def drain():
        nonlocal ends
        reply = link.read_update()
        if reply.get("partial"):
            return
        if reply["unit_closed"]:
            if reply["frame"] != reply["committed_frame"]:
                raise RuntimeError("Visual boundary mismatch")
            history.extend(reply["observed_frames"])
        if reply["text"]:
            parts.append(reply["text"])
        ends += int(reply["end"])

    sent = []
    for i in range(len(pcm)//640):
        if i in (0, 60, 70):
            sent.append(time.monotonic()-start)
            link.video(card if i == 60 else blank)
        while link.pending and link.available():
            drain()
        time.sleep(max(0, start+(i+1)*.02-time.monotonic()))
        link.sample(pcm[i*640:(i+1)*640])
    while link.pending:
        drain()
    text = "".join(parts).strip()
    return dict(profile=profile, expected=name, frame_ids=sorted(set(history)),
                flash_ms=round((sent[2]-sent[1])*1000, 2), retained=2 in history,
                text=text, ends=ends, exact=text.rstrip(".").casefold()==name.casefold() and ends==1)


def run(link, out):
    with tempfile.TemporaryDirectory() as tmp:
        pcm = bytes(64000) + utterance("Which customer's name briefly appeared? Just say the name.",
                                       Path(tmp)/"question.wav", 4)
    for i, name in enumerate(("Maya Reed", "Oliver Clark", "Julia Park")):
        profiles = ("live", "responsive") if i%2==0 else ("responsive", "live")
        for profile in profiles:
            result = trial(link, profile, name, pcm)
            print(json.dumps(result), file=out, flush=True)
            print(result, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    os.environ["QWENDIVE_NATIVE"] = "1"
    with parser.parse_args().output.open("x") as output, connect() as engine:
        run(engine, output)
