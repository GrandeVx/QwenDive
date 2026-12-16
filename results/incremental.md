# Incremental visual inference · 15 December 2026

The Mac used the existing SSH tunnel and the [deployed Qwen4-35B-A3B-NVFP4 recipe](spark.md) on GB10. HyperFlare served every request with thinking off, top-k 1 and its existing DFlash2 configuration. No change to the running server, weights or CUDA code was needed for these experiments.

## Pointing at a new button

The [test window](../mac/target.swift) drew a large button on the right, left and center, hiding it between appearances. Each run scored seven scenes including an initial wait. The metric starts at the draw timestamp and ends at the virtual marker update. It includes capture, encoding, transport, inference and AppKit handling. It excludes physical display scanout. Times are rounded to milliseconds. The initial launch contributes to correctness only. The client only captured the test window and generated no real input.

The client used a 640 px long edge. Polling waited 50 ms after each capture. Streaming kept one ScreenCaptureKit stream open and requested up to 60 fps. All modes skipped near-duplicates and discarded stale predictions. The delta path uses connected components on a 128×96 thumbnail to propose a center. Qwen sees a padded crop and can confirm the center, reject it or request full localization. No label recognition runs on the Mac. Timed crop requests use a random identifier before the image. See the [Mac instructions](../mac/README.md) for reproduction.

These were the initial trials, before the small-control and uniform-area checks described below.

| Method | Median appearance, ms | Range, ms | Under 200 ms | All scenes |
| --- | ---: | ---: | ---: | ---: |
| [Polling, full coordinates](live.txt) | 383 | 348–483 | 0/9 | 21/21 |
| [Stream, full coordinates](stream.txt) | 352 | 317–366 | 0/9 | 21/21 |
| [Stream, one-token crop](delta.txt) | 191 | 171–200 | 8/9 | 21/21 |

All nine appearances used a single crop decision in the third row. One reported 200 ms, so the rounded observations establish eight strictly below the threshold. In each group the service completed 21 requests and launched 21 vision graphs without reusing prefix tokens. The [unconstrained pilot](delta-pilot.txt) needed nine requests for seven scenes and reached 543 ms on a fallback. The constrained version allows C, W and ?. The comparisons are sequential runs on one simple layout, with fresh identifiers. They cannot establish a latency guarantee.

## What the prefix cache actually saved

[Raw summaries and counters](anchored.txt) come from the following run. Use a fresh seed for another timing run.

```sh
.venv/bin/python -m lab.prefix_probe --base-url http://127.0.0.1:18895/v1 \
  --grammar --trials 40 --seed 816532 --output results/anchored.jsonl
```

All four modes saw the same 40 synthetic updates in a fixed order. The full view was 1280×720. The known changing tile was 320×144. Twenty updates contained an active Continua button. The others showed Continuo, Continui, Annulla, a disabled button or plain text, four each. The model had one output token, C or W. Times run from the HTTP call to the parsed reply, excluding image preparation, serialization, capture and pointer placement. Each mode used all 40 trials including the first update.

| Input | Median / p95, ms | Prompt / reused tokens | Hits | False positives |
| --- | ---: | ---: | ---: | ---: |
| Full view | 353 / 367 | 955 / 0 | 20/20 | 4/20 |
| Tile alone | 131 / 137 | 148 / 0 | 20/20 | 8/20 |
| Reference and tile in one user message | 413 / 428 | 1041 / 0 | 20/20 | 0/20 |
| Reference in a separate acknowledged turn | 136 / 143 | 1062 / 937 | 20/20 | 2/20 |

The last mode spent 337 ms establishing the reference once, then resent the same user message and actual assistant reply with each new tile. All 40 updates reused 937 tokens apiece. Server counters rose by 37,480 reused tokens, 161 completed requests and 201 vision graph launches. These counts match skipping the reference vision graph for all 40 updates. The 880 visual tokens of the reference were covered by the checkpoint. Each new tile still required all 72 of its visual tokens. The client still transferred both images.

Both false positives in the acknowledged mode were disabled buttons. This is a useful context and latency trade-off on this sample. Different turn framing can change model answers. The test isolates an HTTP pattern with a known update location. It does not show general pixel-level reuse inside an arbitrary changed screenshot. The [earlier unconstrained probe](prefix.txt) also saw no prefix reuse in a single message. That pilot scored literal tokens, so leading whitespace hurt its scores. Its image-token summary was unavailable until the client read the nested multimodal counter.

## Checking small and ambiguous changes

The seven-scene challenge introduced similar labels, an unrelated status, a moved control and a heading. Full-frame streaming scored 4/7. The crop path scored 5/7. It rejected Continuo, but full-frame fallback wrongly pointed at Continui and a plain Continua heading. The three correct positive decisions required 347–381 ms in that run.

The [fixture check](../mac/qwendive.swift) used the three 720 px Spark Flow images and twelve [annotated queries](../fixtures/spark-flow/manifest.json). For a simulated transition it covered a control or distractor with a gray rectangle and then revealed the original. This supplies a favorable change location. It measures correctness only. The [first pass](transition-pilot.txt) avoided a Save/Saved false positive but missed Approve and Set. Full coordinates scored 11/12 and the transition path 10/12.

The client now requires a changed box at least 64×24 pixels at inference size. This conservative heuristic was chosen after seeing those misses. On the [rerun](transition.txt) all twelve examples fell back to the full view. All six positive controls were located, with the original Save/Saved false positive. This preserves the baseline on these fixtures while providing no acceleration for them. The check exits nonzero to expose that failure. An independent set of interfaces and longer idle tests are needed before considering actual input.

In the [size-filter run](guarded.txt), the three standard trials scored 20/21, with a median appearance time of 196 ms. The model pointed at an empty tile after a disappearance. That bad prior point triggered full localization on the following appearance, which took 391 ms. The client now sends uniform regions through full localization too. A blank crop alone gives the model little context. The virtual marker still hides immediately on a detected change, before a fresh reply arrives.

## Live prefix reuse

The [final comparison](comparison.txt) alternated the following two commands three times. Both variants include the size and uniform-area checks. The second keeps the last accepted full request and actual answer in memory. It sends this exchange as a prefix for the next eligible crop. Each full request replaces the reference, so the history stays bounded. A fresh request can still be needed if the model returns a question mark.

```sh
python3 mac/live_check.py --stream --delta --max-edge 640
python3 mac/live_check.py --stream --delta --anchor --max-edge 640
```

| Final method | Median appearance, ms | Range, ms | Under 200 ms | Median wait after disappearance, ms | Correct scenes |
| --- | ---: | ---: | ---: | ---: | ---: |
| Crop | 195 | 177–264 | 6/9 | 288 | 21/21 |
| Crop with full exchange as prefix | 193 | 176–210 | 7/9 | 285 | 21/21 |

All nine appearances with a reference reported 355 cached tokens each, 3,195 total. Across both methods, 42 completions launched 42 vision graphs. Each appearance required a new crop encoding. All disappearances used full localization because the changed region was blank. Reusing the reference made contextual input affordable. A two-millisecond median difference in these small trials is insufficient evidence of a speed advantage over the isolated crop.

With the reference enabled, the challenge still scored 5/7. The three valid positives took 329–363 ms and used full localization. The two false positives again came from full localization on Continui and the heading. The next priority is rejecting visually similar distractors and testing small controls across more applications. Keep the system in pointer-only mode.
