# First native target on NVIDIA GB10

[Experiment and results](../results/native.md) · [Inference architecture](../docs/design.md) · [Python reference](../realtime/venus_stream.py)

This directory is an opt-in CUDA C++ experiment. The live worker never imports it. The Mac needs no compiler for this path. The probe builds a temporary shared library on the Spark using the existing NVIDIA PyTorch image. No service is replaced. Only synthetic speech and fictional screen images enter the probe.

## Run

After [provisioning Venus](../docs/setup.md), use an idle GB10 with room for an additional model copy. Choose an unused directory. The command performs a native build, runs serial and paced replays and retrieves the measurement files. The remote container has no IP network and mounts the checkpoint read-only.

```sh
bash realtime/probe.sh --native results/web/native-gb10
```

The [runner](../realtime/probe.sh) expects macOS with the Samantha voice and the existing Python environment. The compiler must support `sm_121`. Expect several minutes including two model loads. To rescore the local traces without a GPU, run the following command at the repository root.

```sh
.venv/bin/python -m lab.native_report results/web/native-gb10
```

## Boundary of the native code

The [kernel](venus_mlp.cu) implements the gated feed-forward block in the Qwen3 backbone inside Realtime-Venus-Omni. It targets a single contiguous BF16 activation vector of length 4096. The intermediate size is 12288. Each warp reduces one output row, accumulating in FP32.

1. The first launch reads the gate and up matrices together, reuses the activation loads, rounds both dot products to BF16 and applies SiLU and the elementwise product. It writes one BF16 intermediate vector.
2. The second launch projects the intermediate vector back to the hidden dimension.
3. In the weight-only variant, the code reads E4M3 weights and scales the FP32 sums per output row. Activations and the intermediate remain BF16. The original weights stay resident for longer sequences and rollback.

The [bridge](adapter.py) checks layer geometry, activation, contiguity, dtype, device and alignment. The C ABI is internal and assumes those checks. PyTorch owns allocations, tensor lifetime and the current CUDA stream. The kernel issues no device-wide synchronization. The caller must keep weights alive and finish initialization before another stream uses them. These assumptions hold for the two isolated benchmark drivers. Unsupported inputs go to the original module. Multi-token prefill, attention, the output head, speech and vision encoders, token choice and scheduling use the existing implementation.

The [serial driver](bench.py) checks finite output, relative error, actual dispatch, fallback and restoration. The [motion driver](motion.py) exercises the real server scheduler with 20 ms samples, changing screens, split encoders and a single language history. Its times exclude the Mac and SSH. [The scorer](../lab/native_report.py) checks the source digests, output timing, coverage and ordering.

## What qualifies for the runtime

- Measure the isolated operator, matched decoding work and wall-clock interaction separately. Preserve the reference and repeat it after candidate runs.
- Keep a shape-specific fallback. Measure peak memory including temporary packed weights, and distinguish preparation cost from steady state.
- Report changed text, turn timing and missing answers. A faster kernel can still postpone an answer. Repeat with interruptions and short-lived visual events before enabling a new backend.
- Select an implementation for each workload. Large image prefills and one-token generation have different performance characteristics. Keep hardware specifics behind the model adapter so the client and scheduler can be reused.
