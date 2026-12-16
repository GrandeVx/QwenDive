# First native realtime session on GB10

[Machine-readable measurements](runtime.json) · [Runtime and replay commands](../native/README.md) · [Original kernel experiment](native.md)

A Mac sent synthetic English PCM and fictional PNGs over SSH to the installed C++ executable. The worker ran with IP networking disabled, using the existing NVIDIA 26.07 image. The checkpoint was converted once. The executable loads LibTorch, CUDA and the local MLP library. It has no Python interpreter or Python subprocess. The reference service was left in place.

## What reached the model

In the 16 s motion run the Mac sent 800 consecutive 20 ms samples and 80 distinct pictures. It received 160 ordered updates. All **32 of 32** closed units committed the image attached to the closing audio sample. Intermediate images can disappear from the final language history. In a development run the writer used the newest encoded frame even when it arrived after the audio boundary. Pinning the exact image fixed that error.

| Measurement | Observed |
|---|---:|
| Cold connection to worker greeting, including initialization | 5.01 s |
| Median update delay from scheduled end of 100 ms input | 127 ms |
| 95th percentile update delay | 609 ms |
| Maximum update delay | 909 ms |
| First text after last voiced sample, first question | 2,706 ms |
| First text after last voiced sample, follow-up | 2,347 ms |

The delay includes client scheduling, SSH, queueing, inference and return transport. It excludes microphone and display capture. First text measures a different interval from an update acknowledgement. The model was silent during the initial quiet interval, answered “Lily Adams” and “Nora Scott”, and ended both turns. Two answers are too few to estimate general response latency. The current speech gate and 500 ms decisions still dominate the experience.

The earlier Python-hosted hybrid test combined FP8 prefill and native single-token kernels. Both hybrid passes and both PyTorch FP8 passes produced the two expected names. One hybrid pass missed a turn ending. GPU preparation overlapped some of those runs. Their timings are excluded from performance claims. The [original isolated measurements](native.md) remain the operator baseline.

## Session continuity

One 75 s run concatenated the source fixtures without resetting between original conversations. It used the Live prompt throughout, including the final note requests. It changed the source image once per second. This is a stress test of state retention and expiry. It cannot be scored like the [separate-session precision test](venus-precision.md).

- All 750 acknowledgements arrived in order. All 150 decision boundaries used the corresponding frame.
- The language cache removed whole units five times. The worker continued to answer after compression. It recalled Simon Page while the table was hidden.
- Median speech processing took 8.6 ms per 100 ms of PCM. Packet acknowledgement delay was 107 ms at p50 and 526 ms at p95.
- The model produced seven explicit turn endings. It added extra words to one reply and stalled twice near the end. Transport continued through both stalls.

In a separate interruption test, sustained synthetic PCM energy during generation revoked the unpublished answer. The next session started with a fresh Studio prefix. Its first five silent audio updates produced no text and closed at 183 tokens. This tests cancellation mechanics. The energy detector cannot distinguish a correction from a side conversation.

## What the app actually did

The deterministic WebKit check passed all five operations. With the actual model, five isolated Studio requests produced **zero fully correct results** on this run.

| Request | Observed outcome |
|---|---|
| Read the subscriber count | No usable caption |
| Point to the new task field | The pointer appeared at 170, 0, outside the field |
| Write Call Alex | Correct string, incorrect target at 100, 250. WebKit rejected the write |
| Click the first task | No complete command |
| Pin Call Maya | A note was pinned with incorrect words |

In a separate two-question Studio session, the model produced an incomplete click for an informational question. Later it produced the exact text of the note without ending the turn. The client discarded both operations. Allowing six empty decisions before timeout helped one turn close and still left the note unconfirmed. The test deliberately returns failure for these outcomes.

The two desktop profiles share the native worker. Desktop limits the model to captions and pointing. Studio can change fictional page state. These tests used no personal screen, microphone or real desktop input. They establish transport and inference behavior on one host. Grounding and safe, reliable completion remain open.
