"""Offline-only benchmark inside the isolated GPU container."""
import argparse
import json
from pathlib import Path
import time

import torch

from low_precision import precision


def replay(engine, media, mode, path):
    engine.clear()
    with path.open("x") as out, precision(engine.model.llm, mode) as count:
        previous = None
        for line in media.read_text().splitlines():
            item = json.loads(line)
            if item["session"] != previous:
                engine.reset(item["profile"])
                previous = item["session"]
            audio, image = item.pop("audio"), item.pop("image")
            torch.cuda.synchronize()
            start = time.monotonic()
            reply = engine.step(audio, image)
            reply.pop("precision", None)  # Precision is selected outside the session adapter.
            elapsed = round((time.monotonic()-start)*1000, 2)
            out.write(json.dumps(dict(item, mode=mode, projections=count, ms=elapsed, **reply))+"\n")
            out.flush()
        engine.clear()


if __name__ == "__main__":
    from venus import Venus
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("outdir", type=Path)
    parser.add_argument("modes", nargs="+")
    args = parser.parse_args()
    engine = Venus()
    for name in args.modes:
        replay(engine, args.media, name, args.outdir/(name+".jsonl"))
