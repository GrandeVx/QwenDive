"""Nine English questions in one continuous session with changing screens."""
import argparse
import json
import os
import random
import tempfile
from array import array
from pathlib import Path

from lab.native_dialogue import page
from lab.realtime_check import QUESTIONS, frame, utterance
from native.diagnostics.sync import summarize
from realtime.link import connect


def soundtrack(media, level):
    pcm = bytearray(144000)  # 4.5 s, then each clip starts with 500 ms of quiet
    with tempfile.TemporaryDirectory() as tmp:
        for name in ("channel", "search", "customers"):
            if name == "customers":
                clips = [utterance(q, Path(tmp)/"voice.wav", 2) for q, _ in QUESTIONS[:3]]
            else:
                data = (media/f"{name}.pcm").read_bytes()
                spans = json.loads((media/f"{name}.json").read_text())
                clips = [data[s["start"]*16000:s["stop"]*16000] for s in spans]
            for clip in clips:
                pcm.extend(clip + bytes(9*32000-len(clip)))
    if level == "original":
        return bytes(pcm)
    rng = random.Random(274)
    return array("h", (v//7 + (round(rng.gauss(0, 9)) if level == "noise" else 0)
                       for v in array("h", pcm))).tobytes()


def replay(link, pcm, period, cycles=1, frames=None):
    # Pre-render the moving counter. The third customer question changes names.
    lists = [["Olivia Green", "Henry Cole", "Maya Reed"], ["Sarah White", "Oliver Clark", "Lee Brown"]]
    screens = [[page(i, hotels) for i in range(10)] for hotels in (False, True)]
    screens.extend([frame(names, i) for i in range(10)] for names in lists)
    switches = (31*50, 58*50, 76*50)
    pcm += bytes(-len(pcm) % (period*3200))
    cycle = len(pcm)//640
    pcm = pcm*cycles + bytes(3200)
    link.start("actions")
    rows = []
    for i in range(len(pcm)//640):
        if i >= period*5+5 and (i-5) % (period*5) == 0:
            while link.pending:
                rows.append(link.result())
        j = i % cycle
        if i < cycle*cycles and (j % 20 == 0 or j in switches):
            scene = sum(j >= boundary for boundary in switches)
            png = screens[scene][(j//20) % 10]
            key = link.video(png)
            if frames is not None:
                frames[key] = png
        link.sample(pcm[i*640:(i+1)*640])
    while link.pending:
        rows.append(link.result())
    if len(rows)*3200 != len(pcm):
        raise ValueError("Missing replies")
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--level", choices=("original", "quiet", "noise"), default="quiet")
    parser.add_argument("--ms", type=int, choices=(500, 1000), default=1000)
    args = parser.parse_args()
    os.environ.update(QWENDIVE_NATIVE="1", QWENDIVE_SYNC="1")
    samples = soundtrack(args.directory/"media", args.level)
    period = args.ms//100
    with connect(dialogue_ms=args.ms) as engine:
        rows = replay(engine, samples, period)
    result = summarize(rows, True, period)
    path = args.directory/f"long-{args.ms}-{args.level}.json"
    path.write_text(json.dumps(rows))
    print(result)
    print("End markers", [r["seq"]/10 for r in rows if r["end"]])
