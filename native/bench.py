"""Offline GB10 experiment. No sockets, desktop media or model writes."""
import argparse
import json
import math
import time
from contextlib import nullcontext
from pathlib import Path
from statistics import median

import torch

from adapter import NativeMLP, install, library
from low_precision import precision
from venus import Venus


def relative_error(y, reference):
    if not torch.isfinite(y).all():
        raise ValueError("Nonfinite output")
    return float((y.float() - reference.float()).norm() / reference.float().norm().clamp_min(1e-8))


def microbench(base, lib):
    generator = torch.Generator(device="cuda").manual_seed(42)
    inputs = torch.randn(16, 1, 4096, device="cuda", dtype=torch.bfloat16, generator=generator)
    paths = dict(torch_bf16=base, cuda_bf16=NativeMLP(base, lib, False),
                 cuda_w8=NativeMLP(base, lib, True))
    results = {}
    reference = torch.stack([base(x) for x in inputs])
    for name, run in paths.items():
        y = torch.stack([run(x) for x in inputs])
        error = relative_error(y, reference)
        if error > (0.15 if name == "cuda_w8" else 0.01):
            raise ValueError(f"{name} relative error {error}")
        if run is not base:
            assert run.hits == len(inputs)
            assert torch.equal(run(inputs[:2]), base(inputs[:2]))
            assert run.fallbacks == 1
        results[name] = dict(relative_l2=error, batches_us=[])

    # Rotate first position. Report distributions of 16-call batch means.
    names = list(paths)
    for _ in range(24):
        for name in names:
            start, end = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
            start.record()
            for x in inputs:
                paths[name](x)
            end.record()
            end.synchronize()
            results[name]["batches_us"].append(round(1000*start.elapsed_time(end)/len(inputs), 2))
        names.append(names.pop(0))
    for item in results.values():
        values = sorted(item["batches_us"])
        item.update(p50_us=round(median(values), 2), p95_us=values[math.ceil(.95*len(values))-1])
    return results


def replay(engine, media, mode, lib, output):
    engine.clear()
    llm = engine.model.llm
    previous = None
    original = [layer.mlp for layer in llm.model.layers]
    modules = install(llm, lib, mode == "cuda_w8") if mode.startswith("cuda_") else nullcontext([])
    packed = precision(llm, "mlp8") if mode == "torch_mlp8" else nullcontext()
    torch.cuda.reset_peak_memory_stats()
    with modules as layers, packed, output.open("x") as out:
        for record in media:
            item = record.copy()
            if item["session"] != previous:
                engine.reset(item["profile"])
                previous = item["session"]
            audio, image = item.pop("audio"), item.pop("image")
            hits = sum(m.hits for m in layers)
            torch.cuda.synchronize()
            start = time.monotonic()
            reply = engine.step(audio, image)
            torch.cuda.synchronize()
            elapsed = round(1000*(time.monotonic()-start), 2)
            reply.pop("precision", None)
            item.update(mode=mode, ms=elapsed, native_calls=sum(m.hits for m in layers)-hits,
                        projections=3*len(original) if mode != "torch_bf16" else 0, **reply)
            print(json.dumps(item), file=out, flush=True)
        counts = [(m.hits, m.fallbacks) for m in layers]
        if layers and (len(set(counts)) != 1 or min(counts[0]) == 0):
            raise ValueError("Unexpected native coverage")
        engine.clear()
    assert original == [layer.mlp for layer in llm.model.layers]
    return dict(calls_per_layer=counts[0] if counts else None,
                peak_mib=round(torch.cuda.max_memory_allocated() / 2**20))


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    prop = torch.cuda.get_device_properties(0)
    if (prop.major, prop.minor) != (12, 1):
        raise ValueError("This probe targets sm_121")
    media = [json.loads(line) for line in args.media.read_text().splitlines()]
    lib = library(args.out/"venus_mlp.so")
    engine = Venus()
    torch.cuda.synchronize()
    with torch.cuda.stream(torch.cuda.Stream()):
        bench = microbench(engine.model.llm.model.layers[0].mlp, lib)
    torch.cuda.synchronize()
    info = dict(device=prop.name, torch=torch.__version__, cuda=torch.version.cuda,
                microbench=bench, runs={})
    print("MLP us", {k:v["p50_us"] for k,v in bench.items()}, flush=True)
    (args.out/"info.json").write_text(json.dumps(info))
    # Warm up on the same initial input, then bracket the variants with BF16.
    engine.reset("default")
    engine.step(media[0]["audio"], media[0]["image"])
    for label in ("torch_bf16", "cuda_bf16", "cuda_w8", "torch_mlp8", "torch_bf16_repeat"):
        print(label, flush=True)
        mode = label.removesuffix("_repeat")
        info["runs"][label] = replay(engine, media, mode, lib, args.out/(label+".jsonl"))
        (args.out/"info.json").write_text(json.dumps(info))


if __name__ == "__main__":
    main()
