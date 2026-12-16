"""Profile one synthetic Venus turn on the Spark. Never used with desktop media."""
import argparse
import collections
import json
from pathlib import Path
import time

import torch


def coverage(events):
    # Union of kernel and copy intervals across all streams, without double counting.
    end = total = 0
    for start, stop in sorted(events):
        total += max(0, stop - max(start, end))
        end = max(stop, end)
    return round(total / 1000, 3)


def profile(engine, mode, source="/work/input.json", prefix_turns=1):
    blocks, image = json.loads(Path(source).read_text())
    engine.reset(mode)
    for _ in range(prefix_turns):
        for audio in blocks:
            engine.step(audio, image)
    for audio in blocks[:3]:
        engine.step(audio, image)
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    with torch.profiler.profile(activities=[torch.profiler.ProfilerActivity.CPU,
                                           torch.profiler.ProfilerActivity.CUDA]) as p:
        start = time.monotonic()
        result = engine.step(blocks[3], image)
        wall = round(1000*(time.monotonic()-start), 3)
    gpu = [e for e in p.events() if e.device_type == torch.autograd.DeviceType.CUDA]
    kernels = collections.Counter()
    for e in gpu:
        kernels[e.name] += e.time_range.elapsed_us()
    if not gpu:
        raise RuntimeError("No CUDA trace, check CUPTI access")
    return dict(mode=mode, prefix_turns=prefix_turns, wall_ms=wall, result=result, activities=len(gpu),
                active_ms=coverage((e.time_range.start, e.time_range.end) for e in gpu),
                peak_mib=round(torch.cuda.max_memory_allocated()/2**20),
                top_device_us=[(k[:150],round(v)) for k,v in kernels.most_common(10)],
                ops_us={e.key:round(e.self_device_time_total) for e in p.key_averages()
                        if e.key in ("aten::cat","aten::mm","aten::copy_","aten::bmm")})

if __name__ == "__main__":
    from venus import Venus
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fp8", action="store_true")
    parser.add_argument("--source", default="/work/input.json")
    parser.add_argument("--prefix-turns", type=int, default=1)
    parser.add_argument("modes", nargs="+", choices=["dynamic", "fixed", "graphs"])
    args = parser.parse_args()
    engine = Venus()
    for mode in args.modes:
        print(json.dumps(profile(engine, mode, args.source, args.prefix_turns)), flush=True)
        engine.clear()
    if args.fp8:
        from fp8_probe import probe
        print(json.dumps(dict(fp8=probe(engine))), flush=True)
