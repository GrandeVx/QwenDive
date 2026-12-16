# Venus precision and video preparation · 16 December 2026

**Decision.** Keep BF16 as the default. Expose FP8 and early image processing independently for desktop experiments. Keep NVFP4 and mixed FP4/FP8 in the isolated benchmark. [Raw metrics and model outputs](venus-precision.json) · [Run instructions](../realtime/README.md#precision-and-image-preparation).

## Synchronized engine replay

The same 75 one-second blocks of synthetic English audio and PNGs went to each variant on GB10. A clock changed every frame. Input digests, session boundaries and prompts were checked. Each run used three separate contexts. Timing includes decoding of media, vision, speech and text generation on the server. It excludes collection, network, weight preparation and session setup. No blocks were held. The eleven checks comprise four seconds of silence, eight spoken visual tasks and two exact note commands. Names must appear in order without other names from the lists. A spoken task requires one end-of-turn signal.

| Projection precision | Checks | Median ms | p95 ms | Median ms with text |
|---|---:|---:|---:|---:|
| BF16 | 11/11 | 259 | 682 | 594 |
| FP8 MLP only | 11/11 | 218 | 585 | 502 |
| FP8 | 11/11 | 209 | 502 | 464 |
| Mixed | 9/11 | 192 | 393 | 331 |
| NVFP4 | 8/11 | 181 | 364 | 353 |
| BF16 after restoration | 11/11 | 255 | 679 | 597 |

The full variants replace 252 projections. The MLP-only run replaces 108. Mixed uses NVFP4 for MLP layers 4 through 31 (zero indexed) and FP8 elsewhere. The NVFP4 implementation uses Transformer Engine 2.17 with 16-row padding, swizzled scales and scaled matrix multiplication. An initial TorchAO path fell back to dequantization and was stopped after four blocks. Those incomplete results are excluded. The BF16 control was repeated after restoring the original modules.

NVFP4 separated the first and last names in one otherwise correct answer, which the strict scorer rejected. It added a period to both the note text and ERASE. The latter fails the real command parser. The mixed variant read the first row instead of the second, then failed to recall the intended name. FP8 returned the same final strings as BF16, with two different onset blocks. This narrow exercise does not establish accuracy on new apps or real voices.

## Longer comparison with the earlier BF16 run

All 137 audio and image hashes matched the [previous fixed-cache replay](gb10.md). FP8 returned the same names for 26/26 prompts and preserved both window shifts. Median round trip from the Mac fell from 297 to 246 ms. The two runs were at different times. Both repeated the same four questions. On six repetitions of the same question FP8 began one full media block later. Accounting for the faster compute, the first text in those turns was still projected to arrive about 0.85 s later on a one-second schedule. In the other 20 turns the first answer was in the same block. These are replay projections without microphone or display latency.

## Timed desktop replay

The Mac desktop controller sent 16 one-second blocks per profile to the deployed service over SSH. A synthetic source replaced the microphone and the screen. It delivered PCM every 100 ms in real time. For four blocks the candidate image changed 900 ms into collection. Both staged profiles reused 12 previews, discarded all four outdated ones and returned the same two names as the controls. Preparing a preview took a median 108 ms for BF16 and 107 ms for FP8, mostly overlapping audio collection.

| Profile | Median delay (ms) | Maximum delay (ms) |
|---|---:|---:|
| BF16 | 280 | 636 |
| BF16 with early video | 199 | 537 |
| FP8 | 230 | 511 |
| FP8 with early video | 144 | 481 |

Delay starts when the audio block is complete and ends when the Mac receives the result, including listening decisions. It excludes the preceding second of audio collection and UI rendering. This small sample does not measure when a user first sees an answer. The preview can transmit one extra image per second, including transient content, and consume GPU time when discarded. The rate stays at one decision per second.

## Pauses, interruptions and notes

The adaptive replay used 116 identical input hashes, four questions repeated twice, six seconds of trailing silence and six additional seconds before each subsequent question. The runtime held 73 quiet blocks for BF16 and 61 for FP8, so the model processed different subsequences of the same stream. BF16 returned the target in 8/8 turns. FP8 returned it in 7/8. It skipped Maya Reed, then named Lee Brown from the new list before answering Sarah White. The inclusion check credits that third turn even though it contained an unrelated answer. This single paired run cannot establish how frequently this happens.

In a separate replay, the first answer fragment arrived in block 4. We immediately changed the list and sent “Stop. Now only the last name on the new list.” with a half-second audio lead-in. Both profiles continued the previous list in blocks 5 and 6, ended in block 7 and never said David Day. A second run reproduced the same trace for each profile. It does not isolate a cause in the model or the runtime. In another session, FP8 notes produced the expected pin and erase events through the desktop parser. BF16 answered two short questions after the profile switch.

To reproduce the conversational tests, use new trace paths. The interruption command returns a failure status when either profile misses the correction.

    .venv/bin/python -m lab.realtime_check --profile default --pause 6 --rounds 8 --trace baseline.jsonl
    .venv/bin/python -m lab.realtime_check --profile fp8 --pause 6 --rounds 8 --trace fp8.jsonl
    .venv/bin/python -m lab.precision_check --interrupt interruption.jsonl
