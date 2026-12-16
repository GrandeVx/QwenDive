# Progressive speech encoding on GB10 · 16 December 2026

[Paired measurements](audio-encoder.json) · [GPU probe](../realtime/audio_probe.py) · [Scoring](../lab/audio_check.py) · [Previous end-to-end trials](streams.md)

## Where the half second comes from

The Mac captures consecutive 320-sample frames at 16 kHz. The split profile accumulates 25 frames before sending PCM. Each audio submission currently pins a visual frame, occupies a pending slot and triggers a language update. A 20 ms packet passed through that same path would ask for 50 language updates per second and shorten the five-slot queue to 100 ms.

The checkpoint uses 160-sample mel hops, a convolutional stride of two, then average pooling over five projected states. Its first call prepends silence for context. The processor rounds 35 ms of padding down to a hop boundary and the wrapper carries the surplus samples forward. Early features describe the start of the stream with this boundary context. Arrival of a feature does not imply recognition of the latest syllable.

The unmodified pool rejected 20, 50 and 80 ms with one, three and four projected states respectively. Among multiples of the 20 ms capture interval, 100 ms is the first working size. For the 20 ms experiment only, the probe exposes the state before pooling and applies the original pool after five successive forwards. The audio attention cache advances once per packet. Pooling later preserves token count. Attention sees all positions within the current block, so changing block size changes its right context. The audio cache also resets near its position limit. Do not expect equivalent vectors.

## Measurement protocol

The offline Spark container uses the existing BF16 weights, fresh sessions and synthetic English speech. No real microphone, desktop, speech transcription or training. The encoder test plays the same 36 seconds at each size, including silence, after warm-up. All modes must emit 360 tokens. Per-call elapsed time includes PCM conversion, mel extraction, neural encoding and CUDA synchronization. The 20 ms variant also includes the deferred pool. These are elapsed times on the encoder path, not GPU utilization. Processing runs serially as fast as possible.

The queue projection schedules arrivals every packet period and makes each job wait for the preceding job to finish. First and fifth token times are measured from the start of each aligned 500 ms interval. This projection excludes the network, cold start, competing vision and generation, and UI. A 200 ms packet spans alternate 500 ms boundaries so it is only a throughput control.

The paired language replay uses two fresh sessions, 60 seconds of PCM, eight spoken requests and one quiet interval. It presents the same synthetic screen for both half-seconds of each source second. At every 500 ms boundary the language model receives five audio tokens and the acoustic gate gets the original PCM. The evaluator checks input digests, ordering, target names, distractors and turn endings. It allows extra words. One pass over eight requests cannot establish equivalence.

## Timing and quality

The first run put median availability of the first token at 509.2 ms for 500 ms packets and 109.6 ms for 100 ms packets. Both modes passed 8/9 checks. The baseline added unrelated speech after Simon Page and failed the recall check. At 100 ms the correct name Lily Adams lacked an end marker in its turn. The second run below repeats the same source with an added 20 ms variant.

| Encoder packet | Call p50 / p95 | Work per audio second | Calls over period | First token p50 | All five p50 | Checks passed |
|---|---:|---:|---:|---:|---:|---:|
| 500 ms | 10.3 / 15.9 ms | 21.3 ms | 0/72 | 510.3 ms | 510.3 ms | 8/9 |
| 200 ms | 9.8 / 14.1 ms | 50.2 ms | 0/180 | — | — | — |
| 100 ms | 9.4 / 13.5 ms | 97.4 ms | 0/360 | 109.3 ms | 509.7 ms | 8/9 |
| 20 ms | 9.3 / 13.5 ms | 472.3 ms | 0/1800 | 109.6 ms | 509.4 ms | 8/9 |

At 20 ms the model missed recall and appended an unrequested sentence after listing the three correct names. All 1,800 forwards met the 20 ms deadline in isolation, with a worst case of 17.05 ms. This leaves little margin for contention. The first four forwards in every group advance internal acoustic state without producing a pooled token.

Both 500 and 100 ms runs reproduced all 120 decision records of their respective first runs. Mean token cosine similarity to the 500 ms reference was 0.896 for 200 ms, 0.866 for 100 ms and 0.771 for 20 ms. Silence is included. This measures representation change, not task accuracy.

On the 100 ms path, median mel extraction grew from 1.14 ms in the first four seconds to 4.21 ms between 20 and 30 seconds. The pinned processor recomputes log mel over its rolling buffer, sliding by ten seconds at thirty seconds. Any incremental replacement must handle centered FFT overlap, the normalization switch near five seconds, window maxima and the new left edge after a slide. A parity test across these boundaries should precede any kernel rewrite.

A separate SSH echo test sent 50 synthetic packets per size on an established connection, with a length acknowledgement and no concurrent video. Median / p95 round trip was 6.18 / 8.33 ms for 20 ms and 8.08 / 10.60 ms for 100 ms. These are transport checks only. The deployed link also sends images and can queue audio behind a large PNG.

## What to try next

1. Give the Spark 20 ms packets with sequence and capture time. Keep their queue bounded in milliseconds. Use a separate audio channel or fragment large images if head-of-line blocking shows up. Detect interruption immediately on the acoustic path. Keep the 100 ms native encoder as the first candidate. The 20 ms neural experiment costs 4.8 times as much and yields the same token cadence.
2. Store acoustic tokens in order. Let the language writer select the most recent eligible visual frame by timestamp. Avoid a vision prefill for each packet. Keep the 500 ms writer as control and first measure with simultaneous video and generation. Include queue age, worst gaps, late packets and stale answers.
3. To change user-visible latency, test an earlier decision after speech release against the 500 ms control. With the existing 160 ms quiet rule, the eight final releases in this fixture would wait a median 190 ms for the 500 ms clock and 40 ms for a 100 ms clock, using the midpoint of the two middle observations. However, the faster clock exposes five internal pauses, up from two. This is a timing simulation, not observed premature replies. Score speech overlap, false starts, end markers, interruptions, recall and time from last voiced sample to first visible text. Do not equate any first-token projection with a faster spoken answer.

Reproduce with the [isolated probe](../realtime/README.md#progressive-audio-experiment). The desktop and installed service were left unchanged.
