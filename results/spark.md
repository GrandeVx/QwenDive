# QwenDive on GB10 · 15 December 2026

## What ran

The active service on the GX10 was **Qwen4-35B-A3B-NVFP4**. Its [single-Spark recipe](https://github.com/sxuff/qwen4-35b-a3b-single-spark/tree/fe06b6a76094e7ca9c12e7b6b8a5c209d300706d) is pinned at `fe06b6a`. The checkout in `/srv/ai/qwen4-35b-spark` uses HyperFlare `f705086b` and recipes `d248db6` with local scheduler and DFlash2 patches. These measurements apply only to that installation. The experiments did not change the service or its weights.

- The active user unit `qwen4-35b.service` serves loopback port 8894. Its throughput scheduler uses a 60G memory limit, 4G prefix cache, RAM embeddings, seven draft tokens and adaptive verification. DFlash2 proposes tokens for Qwen to verify. It makes no independent action decisions.
- The scheduler environment sets `FLARE_PREFILL_PRIORITY=16`, `FLARE_COLD_CHECKPOINT_PRIOR=1` and `FLARE_SPEC_WIDTH_BY_BATCH=8:3`. Reproduce the running unit over upstream benchmark defaults.
- HyperFlare clamps temperature to the exported range (minimum 0.7 here). The client sets `top_k=1` for greedy decoding, disables thinking, and sets `reasoning_effort=off`. A probe returned zero reasoning tokens. An incompatible vLLM regex was ignored, while a forced Lark literal returned exactly that literal.
- The primary client ran on the Spark with Python 3.12.3 and Pillow 10.2.0. The Mac check used Python 3.9.6 and Pillow 11.3.0 via the existing SSH tunnel on port 18895 and compatibility bridge on 8895. Different images, rendering versions and paths prevent interpreting that difference as pure network time.

## Method

Each run used `--hyperflare --trials 60 --warmup 3`. The main seed ranges were chosen for 30 positive and 30 negative frames before inference. The final holdout used the next independent round seed without balancing. All scenes are synthetic. For ordinary runs the next scene becomes available after the preceding reply. Only burst runs impose a deadline. See the [CLI and scoring definitions](../EXPERIMENTS.md).

The primary series used fresh images. Changes in `flare_graph_launches_total{kind="vision"}` matched sent requests plus warmups, with no increase in `flare_cache_reused_tokens_total`. Replaying an identical idle prompt in a separate probe took 41 ms after 191 ms on its first submission, with all 296 prompt tokens cached. Changing the image invalidates that comparison.

## Results

All times are milliseconds. First content includes positive and negative frames. Hit latency is measured only on correct positive replies. Invalid replies count as errors in accuracy and are never interpreted as an action.

| Run | Seed | First content p50 | Hit p50 / p95 | Hits / positives | False actions / negatives | Invalid |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Presence with scores, 640×360 | 2000 | 140 | 140 / 147 | 30/30 | 0/30 | 0 |
| Click, 320×180 | 3013 | 107 | 249 / 281 | 29/30 | 0/30 | 0 |
| Click, 640×360 | 1031 | 145 | 278 / 328 | 30/30 | 0/30 | 0 |
| Click, 1280×720 | 7062 | 328 | 448 / 488 | 30/30 | 0/30 | 0 |
| Click, 640×360, Lark | 4000 | 146 | 329 / 339 | 30/30 | 0/30 | 0 |
| Mac to Spark, click, 640×360 | 8000 | 168 | 300 / 326 | 28/30 | 0/30 | 2 |
| Dense click, 640×360 | 9045 | 144 | 274 / 322 | 29/30 | 15/30 | 1 |
| Dense click, 1280×720 | 9045 | 324 | 452 / 480 | 30/30 | 8/30 | 1 |
| Dense click, 640×360, strict prompt | 9045 | 145 | 255 / 292 | 30/30 | 2/30 | 0 |
| Dense presence with scores, 640×360 | 10014 | 137 | 138 / 146 | 29/30 | 20/30 | 0 |
| Dense presence with scores, 640×360, strict prompt | 10014 | 140 | 141 / 149 | 30/30 | 0/30 | 0 |
| Dense click, strict prompt, 640×360, holdout | 12000 | 144 | 253 / 284 | 28/29 | 2/31 | 1 |

For paired dense runs, equal seeds preserve the layout. The strict prompt repeats the same images with a different instruction. The service still launched one vision graph per request. Other rows with different seeds are exploratory comparisons. The two invalid Mac replies omitted the space after C. The first dense prompt generated a malformed answer on one additional negative at each resolution. The hit rate alone hides both kinds of failure.

### Replacement under load

At 640×360 with the default click prompt, every sent scene was classified correctly. Timing changed the outcome.

| Scene lifetime | Seed | Sent / scheduled | Dropped | Stale replies | Timely hits / scheduled targets | Timely correct incl. waits |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 200 ms | 5038 | 52/60 | 8 | 49 | 0/30 | 3/60 |
| 300 ms | 6007 | 60/60 | 0 | 2 | 28/30 | 58/60 |

The last frame stays until answered. At 200 ms that final wait accounts for one timely result despite taking 308 ms. This simulates the entire scene being replaced. A cursor blink or unrelated animation should not automatically invalidate a stable target in a real client.

### First-token scores

In the default dense presence run, requiring conditional P(C) ≥ 0.90 in an offline replay would keep 22/30 targets and 1/30 false positives. At 0.95 it would keep 17/30 targets with zero observed false positives. These are exploratory thresholds on the same sample. The strict instruction alone did better here. A presence prompt changes the distribution relative to a coordinate prompt, so a separate presence call cannot stand in for the first token of that same generation.

Inspect the full-vocabulary mass too. For seed 2055 the model emitted a space-prefixed C, accepted by the syntax check after stripping whitespace. The literal W and C tokens together accounted for only 1.59% of the distribution. A high conditional probability alone can therefore be misleading.

## Engine experiment

For the isolated build, GPU measurements and DFlash2 comparison, see [the profiling report](engine.md).

Keep the deployed recipe as the control. The first change worth isolating is [GPU timing by graph kind](../patches/hyperflare-graph-timing.patch). The patch passed `git apply --check --whitespace=error` against the installed HyperFlare tree. The measurements above used the unmodified service. The isolated profiling build is described separately.

In a separate checkout at the pinned revision, the patch reuses the CUDA durations already available to Helios. For each kind, divide the change in `flare_replay_gpu_nanoseconds_by_kind_total` by the change in `flare_replay_gpu_samples_by_kind_total` and by one million. A zero sample delta means no measurement. This gives mean milliseconds per timed graph including readiness waits. Measure vision, prefill, decode and speculative verification separately on an otherwise idle endpoint. Multiple graphs may serve one request.

Next, compare short-output decoding with and without speculative verification on the same workload, controlling cache hits and checking tail latency. Repeat with smaller targets, varied themes, transient overlays and longer idle sequences before considering real actions. The pilot has few negatives, large buttons and no capture latency. Zero observed errors on a small set cannot establish a safe autonomous action rate.
