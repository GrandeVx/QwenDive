"""One-layer probe on the Spark. Temporary tensorwise FP8 copies, no weight changes."""
import json
from statistics import median

import torch


def quantize(x):
    scale = x.abs().amax().float().clamp_min(1e-8) / 448
    return (x.float()/scale).clamp(-448,448).to(torch.float8_e4m3fn), scale


def measure(fn):
    for _ in range(5):
        fn()
    samples = []
    for _ in range(9):
        start, end = torch.cuda.Event(enable_timing=True), torch.cuda.Event(enable_timing=True)
        start.record()
        for _ in range(20):
            fn()
        end.record()
        end.synchronize()
        samples.append(start.elapsed_time(end)*1000/20)
    return round(median(samples), 2)


@torch.inference_mode()
def probe(engine):
    results = []
    rng = torch.Generator(device="cuda").manual_seed(42)
    layer = engine.model.llm.model.layers[0]
    for name in ("gate_proj", "down_proj"):
        linear = getattr(layer.mlp, name)
        w, weight_scale = quantize(linear.weight)
        for n in (1, 2, 77):
            x = torch.randn(n, linear.in_features, device="cuda", dtype=torch.bfloat16, generator=rng)
            def fp8():
                activation, scale = quantize(x)
                return torch._scaled_mm(activation, w.t(), scale_a=scale, scale_b=weight_scale,
                                        out_dtype=torch.bfloat16)
            base = linear(x).float()
            entry = dict(projection=name, tokens=n, bf16_us=measure(lambda: linear(x)))
            try:
                error = (fp8().float()-base).norm()/base.norm()
                entry.update(fp8_us=measure(fp8), relative_l2=round(error.item(), 5))
            except RuntimeError as exc:
                entry.update(unsupported=str(exc).splitlines()[0][:240])
            results.append(entry)
    return results


if __name__ == "__main__":
    from venus import Venus
    print(json.dumps(probe(Venus())))
