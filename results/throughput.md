# GB10 duplex execution · 16 December 2026

A real desktop session on the earlier version logged 147 blocks. Median block-end to result was 904 ms and the 95th percentile was 3,612 ms. At the worst point (6,128 ms), 4,914 ms had already elapsed in the Mac queue, 487 ms were spent in prefill and 545 ms in decode. The rest includes image conversion, transport and service overhead. Neither speech nor images were retained. This trace identifies a backlog but cannot be replayed as an exact before/after comparison.

## Controlled replay

See [commands and runtime details](../realtime/README.md#spark-execution-path) and [packet data](throughput.json). These are serial wall times for the Spark service from the Mac, including SSH. They exclude loading, prompt setup, scheduled waiting and the time to collect each second of audio. The tests sent every block, with silence holds disabled. Both versions use the same BF16 model and greedy sampling. Each condition was run once, without an isolated GPU reservation.

### Two customer lists

Four questions repeated five times, with a two-second tail and 105 blocks total. The original run used the previous service. The second used the new service immediately after model loading. Both used the same voice, screen generator and questions. This pair predates the addition of per-block input hashes.

| Metric | Original | Optimized |
|---|---:|---:|
| Turns containing target name | 20/20 | 20/20 |
| Median round trip | 768 ms | 321 ms |
| 95th percentile | 1,427 ms | 739 ms |
| Median for blocks carrying text | 1,244 ms | 690 ms |
| Median prefill | 440 ms | 149 ms |
| Blocks over one second | 26 | 0 |
| Block 100 | 2,347 ms | 386 ms |

The new adapter reused visual features on 95 blocks and evicted 2,088 tokens in one operation at block 100, leaving 5,948 tokens. The earlier adapter did not report cache length. Timings measure the combined changes. Individual improvements cannot be attributed to a specific kernel without an ablation.

### Changing screen and longer answers

The second pair used the reference and fast profiles in the same resident service, with a different clock on every frame. All 44 input SHA-256 digests matched between the two runs. Neither session reused vision features. Both returned all three names in order on all four turns. The clock defeats exact frame caching but the layout remains simple. This is not a scrolling real desktop.

| Metric | Reference | Optimized |
|---|---:|---:|
| Median round trip | 633 ms | 322 ms |
| 95th percentile | 1,189 ms | 777 ms |
| Median for blocks carrying text | 1,078 ms | 718 ms |
| Blocks over one second | 8 | 0 |

Across both pairs, all 149 blocks matched the corresponding reference for text, listening state and end-of-turn flags. This does not imply identical logits or general accuracy. A one-second input cadence can still miss short events. Wall time from a spoken request to a visible response includes chunk alignment, model turn-taking, transport and display. None of the packet percentiles alone measures it.

## Regression checks

The updated service passed the adaptive eight-turn replay with long pauses (8/8). The notes profile produced the expected pin and erase events. A separate desktop controller replay at real-time pace returned both customer names with an approximately eleven-second pause. Its 27 acknowledged blocks had a maximum observed queue wait of 0 ms. A second simultaneous connection was rejected. These checks used synthetic audio and screenshots.

## Next measurements

Instrument capture timestamp, frame age at model entry and first visible text or pointer movement on the same Mac clock. Measure a real session before setting a subsecond target. Compare shorter audio units and a separate visual update cadence only on a backend whose native input contract supports them. Profile GPU kernels, cache copies and CPU launch gaps separately before introducing custom C++ or CUDA code.
