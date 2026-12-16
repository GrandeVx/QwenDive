# Measurement notebook

[Project home](../README.md) · [Design review](../docs/design.md) · [Experiment commands](../EXPERIMENTS.md)

These 30 reports cover the December 15–16, 2026 experiments. Start with [Studio](studio.md) for user-visible behavior and [Flow](flow.md) for the current scheduling design. The studies used different prompts, fixtures and timing boundaries. Read the protocol in each report before comparing numbers. The repository includes selected synthetic traces, annotations and aggregates. Private desktop and microphone sessions are excluded.

## Native audio and vision on Venus

| Study | Main observation or question |
|---|---|
| [Synchronizing generation](sync.md) | Three delivery schedules, matched decisions and interruption checks for pending proposals |
| [Revisable streaming speech](revision.md) | Closer audio features, with opposite answer rankings in serial and paced six-question trials |
| [Listen and speak logits](logits.md) | Matched histories, encoder swaps and empty speech blocks in Mac control |
| [Continuous observation](continuity.md) | Brief visual events, independent listen decisions, adaptive pauses and streamed text |
| [Native runtime](runtime.md) | Mac-to-GB10 speech, moving screens, cache rollover, interruption, reset and Studio actions |
| [CUDA C++ on GB10](native.md) | Single-token kernels, whole-model replays, numerical differences and paced screen changes |
| [Studio](studio.md) | Five independent requests. Correct subscriber count, three spatial misses and one inaccurate note |
| [Visual density](density.md) | 14 exact readings, eight exact readings with turn end and zero completed points in 15 paired trials |
| [Interruptions and visual memory](flow.md) | Fewer prefix rewrites in motion. Five of nine checks passed in a separate one-minute conversation |
| [Progressive prefill](progressive.md) | Unbounded speculative work accumulated lag. Deferral let 160 audio steps close 32 units |
| [Audio encoder](audio-encoder.md) | A 100 ms input step approached the same first-token availability as 20 ms at much lower encoder cost |
| [Independent encoder streams](streams.md) | Separates ordered speech work, replaceable video and causal history commits |
| [Duplex timing](duplex.md) | Compares 200, 500 and 1000 ms profiles with the same speech and screen inputs |
| [Precision and early video](venus-precision.md) | 75-packet server replay. FP8 retained 11/11 checks at 209 ms median. NVFP4 reached 181 ms and passed 8/11 |
| [KV cache and CUDA Graphs](gb10.md) | Fixed KV plus FlashAttention reduced median packet time. Graphs added little in this trial |
| [Execution throughput](throughput.md) | One 105-block replay fell from 768 to 321 ms median while retaining all 20 expected names |
| [Silence and session continuity](realtime.md) | Reproduces missing replies after pauses with synthetic names and questions |

## Other models and conversational control

| Study | Main observation or question |
|---|---|
| [MiniCPM-o native input](omni.md) | Separates transcription, full-request understanding and streaming action behavior |
| [MiniCPM-o conversation](conversation.md) | Zero of eight full filtering trials passed despite isolated task understanding |
| [Dialogue and work lists](dialogue.md) | Tests adding goals, incidental speech, cancellation and resuming a blocked task |
| [Conversation memory](focus.md) | Tracks why a correction to payment status could lose the month |
| [Continuous Qwen session](continuous.md) | Measures correction timing and actions before the end of speech |
| [Parakeet versus Vosk](parakeet.md) | Paired Italian clips and interruption replays distinguish transcript quality from task completion |
| [Vosk streaming](voice.md) | Separates partial previews, final turns and resulting filter state |

## Qwen4, HyperFlare and visual grounding

| Study | Main observation or question |
|---|---|
| [Incremental text prefill](speech-prefill.md) | Compares a separate prefix request with a native text checkpoint |
| [Visual prefix reuse](engine-prefill.md) | Tests whether a cached image avoids vision execution across transcript changes |
| [Invoices](invoices.md) | 21 runs include compositional filters and a wrong-customer save with similar names |
| [Full-page accounts](web.md) | A paired comparison includes repeated actions, false completion and an unintended edit |
| [Abstention and native crops](precision.md) | On held-out examples the raw decision hit 296/300 positives and accepted 114/300 negatives |
| [Incremental vision](incremental.md) | Median 191 ms on a one-token crop task using local geometric proposals. This result is specific to that task |
| [GPU timing and DFlash2](engine.md) | Isolated engine comparison, output formats, real control size and Mac event timing. [GPU traces](engine/) |
| [First GB10 baseline](spark.md) | Records the deployed Qwen4 recipe, screen sizes, burst behavior and constrained output |

## Reading a result

- **Encoder time** measures internal work. A projected availability adds input accumulation under the study's assumptions.
- **Packet round trip** starts once the client has a packet. Some studies replay as fast as possible. Wall-clock replays also expose queueing.
- **Response delay** here uses the last voiced sample and an observable piece of text. It can include silence detection, waiting for the next unit, prefill and several decoding steps.
- **Action quality** requires the intended effect on the intended target. A legal command, a dot or a turn-end marker is insufficient evidence.
- **Evidence limits** include small samples, synthetic voices, fixed layouts, hardware-specific kernels and changing prompts. Exact percentile definitions, dropped responses and scoring rules are local to each study.
