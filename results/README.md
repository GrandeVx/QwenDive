# Measurement notebook

[Project home](../README.md) · [Design review](../docs/design.md) · [Experiment commands](../lab/README.md)

Start with [the live failure and long replays](sync.md#long-conversations), [the native worker](runtime.md) and [the paired reading and pointing test](density.md). These studies use different prompts, fixtures and clocks. The reports include unsuccessful trials. Only synthetic traces and aggregates belong here.

## Native audio and vision on Venus

| Study | Main observation or question |
|---|---|
| [N2 full generation](n2.md) | Every decoder choice on a fixed prefix, followed by two independent C++ trajectories |
| [N1 fixed history](n1.md) | Identical embeddings, 602 upstream token IDs and four matched cache reductions across 172 decisions |
| [Long-session fidelity](fidelity.md) | Same selected frames and PCM, independent generation across multiple KV cache reductions |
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

The [previous research tree](https://github.com/GrandeVx/qwendive/tree/bb0c7ba4cb00f7425eaa33ad1d198784f12397e8) contains Qwen, HyperFlare, speech recognition and MiniCPM experiments with their original scripts, fixtures and results.

## Reading a result

- **Encoder time** measures internal work. A projected availability adds input accumulation under the study's assumptions.
- **Packet round trip** starts once the client has a packet. Some studies replay as fast as possible. Wall-clock replays also expose queueing.
- **Response delay** here uses the last voiced sample and an observable piece of text. It can include silence detection, waiting for the next unit, prefill and several decoding steps.
- **Action quality** requires the intended effect on the intended target. A legal command, a dot or a turn-end marker is insufficient evidence.
- **Evidence limits** include small samples, synthetic voices, fixed layouts, hardware-specific kernels and changing prompts. Exact percentile definitions, dropped responses and scoring rules are local to each study.
