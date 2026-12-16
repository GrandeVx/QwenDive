# Native single-token inference on GB10

16 December 2026 · [Source and reproduction](../native/README.md) · [Measurements](native.json) · [Earlier GPU profile](gb10.md)

## Why start here?

In the earlier warm GPU trace, PyTorch attributed 531 ms of device work to matrix multiplication in a 603 ms block. The numbers use different clocks. They motivated a test of the actual matrix operations. The 36 feed-forward blocks alone have 3 × 4096 × 12288 weights each. A full single-token pass through those blocks touches approximately 10.1 GiB of BF16 weights if each weight is read once.

Following the model-specific approach of [DwarfStar](https://github.com/antirez/ds4), we wrote a pair of CUDA kernels for this exact shape. The Python controller, speech path, visual encoder and fixed FlashAttention KV cache stayed in place. No weights on disk changed.

## One layer

NVIDIA GB10, compute capability 12.1, CUDA 13.3, NVIDIA PyTorch 26.07. Real weights from the first Venus language layer and 16 seeded random BF16 vectors. Each path saw the same inputs. CUDA events measured 24 batches of 16 calls on a non-default stream, rotating the order. Times below are microseconds per call, computed from batch averages. Initial packing and numerical checks are outside the timed region.

| Implementation | Median µs | p95 µs | Relative L2 error vs PyTorch BF16 |
|---|---:|---:|---:|
| PyTorch BF16 | 1557.12 | 1733.34 | Reference |
| CUDA BF16 | 1228.20 | 1265.81 | 0.0058% |
| CUDA FP8 weights, BF16 activations | 590.03 | 613.71 | 3.02% |

The BF16 path took 21.1% less time with the same weights. Changing the storage format as well reduced time by 62.1% relative to the reference. The error is a vector norm ratio. It says little about task success. Even the unquantized path changes reduction order and can change token selection.

## Whole model with serial input

The [existing precision fixture](../lab/precision_check.py) supplied the same 75 one-second audio and image packets to each path. Eleven checks across three sessions included silence, reading, correction, recall and notes. Greedy generation and the original profile prompts were held fixed. Timings are synchronized server wall time for each call. Excluded costs include audio collection, model load, packing, session reset, SSH and display. We warmed the reference on the first input and repeated it last. Each other path ran once in table order.

| Path | All packets p50 ms | Text packets p50 ms | All packets p95 ms | Slowest ms | Total s | Checks |
|---|---:|---:|---:|---:|---:|---:|
| PyTorch BF16 | 262.72 | 613.67 | 698.25 | 781.27 | 25.87 | 11/11 |
| CUDA BF16 | 263.75 | 572.48 | 641.37 | 725.62 | 25.10 | 11/11 |
| CUDA FP8 weights | 261.64 | 468.42 | 535.70 | 954.89 | 23.81 | 11/11 |
| PyTorch FP8 MLP | 218.75 | 499.23 | 570.16 | 1036.24 | 21.46 | 11/11 |
| PyTorch BF16 repeat | 262.42 | 602.81 | 705.35 | 784.09 | 25.79 | 11/11 |

The two native variants handled only single-vector projections. The existing [PyTorch FP8 MLP](../realtime/low_precision.py) quantizes activations as well as weights and covers larger prefill batches. It won on total time, with one packet over the one-second budget. The weight-only CUDA path reduced total time by 8.0% and used 24,021 MiB of peak PyTorch allocation versus 18,836 MiB initially. Keeping BF16 weights for fallback accounts for most of the increase. The native BF16 variant used 18,836 MiB.

**Did the same decisions happen at the same time?** The BF16 repeat matched the initial text, listening flags and endings on all packets. Native BF16 moved “Paul Brown” one packet later, affecting packets 19–21. Both FP8 paths differed from the reference on nine packets. The native weight-only path produced 60 output tokens versus 51 for the reference. It answered one question with a longer sentence. The scoring rule allows extra words on name questions. All runs reported the same speech-cache reset warning when the audio context reached its limit.

Restricting the comparison to packets with identical nonempty text, input digest, output length, forward count and turn flags leaves 12 matches for CUDA BF16 and nine for CUDA FP8. On those subsets, median decode time fell from 421.39 to 382.79 ms and from 421.39 to 285.02 ms respectively. Earlier context can still differ. The full table retains misses and differences that this subset excludes.

## Paced audio and moving video

A second isolated process ran the actual Live HD server scheduler. It submitted 800 PCM packets at 20 ms intervals, interspersed with 80 distinct fictional screens over 16 seconds. We used the first 16 seconds of the same fixture. All profiles had the same speech detector, 100 ms acoustic steps, 500 ms unit size and visual detail policy. The client, SSH transport, rendering, microphone and physical display were excluded. The first run may include cold work.

The reply clock starts at the end of the last energetic PCM packet in each question and stops when the server emits the first nonempty text. The update delay measures the time from the scheduled end of each 100 ms input step to the corresponding server acknowledgement. A fast acknowledgement may have no text. These are separate measures.

| Path | Update p50 / p95 ms | First name ms | Follow-up ms | Native MLP calls |
|---|---:|---:|---:|---:|
| PyTorch BF16 | 168 / 1053 | 3233 | 2740 | 0 |
| CUDA BF16 | 168 / 896 | 3033 | 2675 | 468 |
| CUDA FP8 weights | 92 / 846 | 2860 | 2546 | 468 |
| PyTorch BF16 repeat | 176 / 988 | 3081 | 2791 | 0 |

All four runs acknowledged 160 acoustic updates, committed 32 visual observations and stayed silent during the quiet interval. “Lily Adams” and “Nora Scott” appeared at updates 90 and 145 with one end marker per question. The native FP8 path returned the first text 221 and 245 ms sooner than the final BF16 reference. The initial and final references themselves differed by 152 ms on the first question. With two questions and one run per candidate, this is a feasibility result. The PyTorch FP8 comparator was only tested in the serial replay.

## Decision

Keep these kernels experimental. The fast path shortened computation within the same two decision intervals. It did not move either answer to an earlier interval or preserve additional screen events. The next comparison should pair the existing fast prefill path with the native single-token kernel and include repeated, alternating runs of both FP8 strategies. Measure missing and premature replies, first useful text, interruptions and visual recall before selecting a default. Keep the 500 ms scheduling and speech-gate experiments separate from that comparison.
