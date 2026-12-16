"""Feed the actual Live HD server scheduler, paced by a synthetic media clock."""
import base64
import json
import threading
import time
from contextlib import nullcontext
from pathlib import Path

import torch

from adapter import install, library
from pipeline import Lane
from venus import Venus


def run(engine, lib, samples, images, mode):
    engine.clear()
    rows, errors = [], []
    done = threading.Event()

    def emit(**reply):
        reply["arrival_ms"] = round((time.monotonic() - start) * 1000, 2)
        rows.append(reply)
        if len(rows) == len(samples) // 5:
            done.set()

    def abort(exc):
        errors.append(exc)
        done.set()

    module = install(engine.model.llm, lib, mode == "cuda_w8") if mode.startswith("cuda_") else nullcontext([])
    with module as layers:
        engine.reset("live")
        lane = Lane(engine.stream(), emit, abort, progressive=True, preempt=True, visual=True)
        try:
            torch.cuda.synchronize()
            initial = sum(m.hits for m in layers)
            start = time.monotonic()
            late = []
            for i, sample in enumerate(samples):
                frame = i // 10 + 1
                if i % 10 == 0:
                    lane.submit(dict(op="video", frame=frame, image=images[frame-1]))
                target = start + (i+1)*.02
                time.sleep(max(0, target - time.monotonic()))
                late.append((time.monotonic()-target)*1000)
                if errors:
                    raise errors[0]
                lane.submit(dict(op="sample", frame=frame, index=i+1, audio=sample))
            if not done.wait(timeout=15):
                raise TimeoutError("Live replay did not drain")
            if errors:
                raise errors[0]
        finally:
            lane.close()
        hits = sum(m.hits for m in layers) - initial
        engine.clear()
    if layers and not hits:
        raise RuntimeError("No native calls")
    return dict(mode=mode, native_calls=hits, max_input_lag_ms=round(max(late), 2), rows=rows)


@torch.inference_mode()
def main():
    packets = [json.loads(line) for line in Path("media.jsonl").read_text().splitlines()][:16]
    pcm = b"".join(base64.b64decode(r["audio"]) for r in packets)
    samples = [base64.b64encode(pcm[i:i+640]).decode() for i in range(0, len(pcm), 640)]
    images = Path("screens.txt").read_text().splitlines()
    if len(samples) != 800 or len(images) != 80 or len(set(images)) != 80:
        raise ValueError("Expected 16 s of PCM and 80 distinct images")
    lib = library("/out/venus_mlp.so")
    engine = Venus()
    for label in ("torch_bf16", "cuda_bf16", "cuda_w8", "torch_bf16_repeat"):
        item = run(engine, lib, samples, images, label.removesuffix("_repeat"))
        Path(f"/out/live-{label}.json").write_text(json.dumps(item))
        print(label, item["native_calls"], [(r["seq"],r["text"]) for r in item["rows"] if r["text"]], flush=True)


if __name__ == "__main__":
    main()
