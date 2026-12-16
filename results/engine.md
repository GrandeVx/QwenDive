# GPU profiling and window tests · 15 December 2026

**Keep adaptive DFlash2 and full coordinates for the Mac pointer.** The short percentage format is promising on large buttons, but missed a small real control. A positive detection is insufficient to automate a click. All desktop tests use a visual marker only.

## Isolated GPU measurement

The GX10 served Qwen4-35B-A3B-NVFP4 on GB10 using the [pinned recipe](spark.md). The original service stayed running. Two temporary processes ran sequentially, first with up to seven DFlash2 drafts and adaptive verification, then with zero drafts and adaptive verification disabled. Both used the same exported core, GPU 0, RAM embeddings, the throughput scheduler, one concurrent request, a 43G serving memory limit, zero warm host prefix memory, and loopback port 18894. These resource settings differ from the shared service. Both temporary processes were stopped.

The [timing patch](../patches/hyperflare-graph-timing.patch) was applied only to a separate copy of the recipe's HyperFlare tree at `f705086b` with its existing scheduler changes. The release executable built from that copy and the targeted Helios test passed. To reproduce in an isolated copy with the recipe toolchain loaded, set `DIVE` to the QwenDive checkout and run from the HyperFlare root.

```sh
git apply --check "$DIVE/patches/hyperflare-graph-timing.patch"
git apply "$DIVE/patches/hyperflare-graph-timing.patch"
cargo build --release --locked --manifest-path flare-cli/Cargo.toml
cargo test --locked --manifest-path helios/Cargo.toml --features server,runtime-core \\
  --lib readiness_metrics_retain_raw_gpu_time_and_count_only_measured_waits
```

Use the isolated binary with the recipe's verified core and trust configuration. Override the host and resources with `--host 127.0.0.1 --port 18894 --no-advertise --offline --max-concurrency 1 --memory-limit 43G --prefix-cache-memory 0`. Use `--mtp-draft-tokens 7 --mtp-adaptive-verification` or `--mtp-draft-tokens 0 --no-mtp-adaptive-verification`. Reserve sufficient free memory for the second model. Run the client from QwenDive on the same host.

```sh
python3 -m lab.profile_gpu click --hyperflare --model Qwen4-35B-A3B \\
  --base-url http://127.0.0.1:18894/v1 --dense --strict-prompt \\
  --seed 43000 --trials 40 --warmup 2 --output gpu-standard.jsonl
```

Each arm measured 40 dense scenes each for standard and compact coordinates (seed 43000), compact with grammar (44011), and presence (45008), plus the 12 Spark Flow queries at 720×450. Each run excluded two warmups. All 344 measured requests launched one vision graph and reused zero cached prefix tokens. The profiler checks launch and timed sample counts for every graph kind. Its metrics reads sit outside the request timer. Durations are the maximum rank-local CUDA interval including readiness waits, summed per kind within each request.

| Task | Drafts | Hits | False positives | Invalid | Hit p50 / p95, ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard, 640×360 | 7 | 20/20 | 0/20 | 1 | 267 / 309 |
| Standard, 640×360 | 0 | 20/20 | 0/20 | 1 | 342 / 353 |
| Compact, 640×360 | 7 | 14/20 | 0/20 | 2 | 216 / 232 |
| Compact, 640×360 | 0 | 15/20 | 0/20 | 2 | 208 / 216 |
| Compact with grammar | 7 | 14/20 | 0/20 | 0 | 206 / 226 |
| Compact with grammar | 0 | 14/20 | 0/20 | 0 | 209 / 220 |
| Presence | 7 | 20/20 | 0/20 | 0 | 139 / 154 |
| Presence | 0 | 20/20 | 0/20 | 0 | 143 / 150 |
| Spark Flow, 720×450 | 7 | 6/6 | 1/6 | 0 | 342 / 368 |
| Spark Flow, 720×450 | 0 | 6/6 | 1/6 | 0 | 419 / 425 |

The invalid standard replies were malformed clicks on a negative frame. A strict decoder discarded them. Median GPU times for correct standard coordinates were 18.6 ms vision, 115.9 ms prefill and 115.9 ms speculative verification. Without drafts they were 18.5, 116.2 and 195.3 ms for vision, prefill and decoding respectively. Medians need not add to client time. Standard hits consumed ten generated tokens, waits consumed two including EOS. On correct waits, client medians were 192 ms with drafts and 184 ms without.

## Shared service

On a separate 40-frame dense set (seed 49002, 640×360) the percentage prompt with an optional separator hit 20/20, with two false suggestions on 20 absent frames. Standard coordinates had the same counts. Median correct localization fell from 257 to 222 ms and p95 from 281 to 229 ms. Five percentage hits arrived within 200 ms. Repeating the identical prompt with a grammar produced cache-sensitive timings excluded from this comparison. On a fresh set (48040), enforcing the separator gave 20/20 hits, zero false positives and a 234 ms median.

The [Spark Flow manifest](../fixtures/spark-flow/manifest.json) pairs six distinct button labels with one positive and one negative example each. The Mac used the local SSH tunnel, the bridge and the original service. Full coordinates hit all six controls at both 720×450 and 1440×900. Median correct localization was 389 and 889 ms respectively. The 720×450 run had a p95 of 409 ms. Both runs wrongly pointed to the **Saved** status for the absent **Save** button. Four concatenated digits only hit 4/6 at 720×450. On a separate Spark-local 800×500 run, percentages hit 5/6 and missed **Approve**. This small, repeated image set is a regression test. It cannot establish a general error rate or isolate network overhead.

## Mac event timing

The [live check](../mac/live_check.py) opens one test window. It measures monotonic elapsed time from the test window's draw call through the virtual marker's show or hide call. This includes polling, capture, PNG encoding, the SSH tunnel, model inference, parsing and updating the overlay. It excludes physical display scanout. Capture can start before a new scene finishes drawing, so the two timing intervals can overlap.

The Mac captured only the test window. No system pointer movement, clicks, key presses or microphone input were used. A session number and scene counter vary the image on each draw. The initial absent scene includes launching Swift and is scored for correctness only. The table shows milliseconds for actual button appearances.

| Long edge | Pause after sample | Right | Left | Center | All scenes correct |
| --- | ---: | ---: | ---: | ---: | ---: |
| 720 px | 200 ms | 661 | 482 | 562 | 7/7 |
| 640 px | 50 ms | 348 | 483 | 401 | 7/7 |
| 640 px | 50 ms | 383 | 371 | 378 | 7/7 |
| 640 px | 50 ms | 410 | 427 | 357 | 7/7 |

All nine appearances at 640 px resulted in a point inside the button within 500 ms (median 383 ms, range 348–483). None met 200 ms. All twelve absent frames at this setting returned W. Across the four timed runs, the endpoint completed 28 requests, launched 28 vision graphs and reported zero reused prefix tokens. The [live log](live.txt) preserves the three 640 px trials.

This compares two combined settings on one simple layout. It does not separate polling cost from resolution, measure a representative error rate or time interaction with arbitrary applications. Shorter pauses increase local capture work. Keep richer input for small controls where necessary.

```sh
python3 mac/live_check.py --interval-ms 50 --max-edge 640
```
