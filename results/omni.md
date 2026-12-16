# MiniCPM-o 4.5 on the Spark

15 December 2026. A Mac replayed seven synthetic Italian clips in six fresh WebKit sessions per cadence. Each test showed the same fictional invoice ledger at 1120×740 with seed 73. The Spark ran the [pinned checkpoint](https://huggingface.co/openbmb/MiniCPM-o-4_5/tree/fb09628e98b1f55d8d5b863e0eccfcdd11bff499) on NVIDIA GB10 with PyTorch 26.07, BF16, SDPA and the standard duplex wrapper. Each unit contained a full image (64 visual tokens) and raw mono audio. The Qwen service stayed running. See the [experiment setup](../omni/README.md) and [machine-readable results](omni.json).

## Whole-utterance controls

In isolation the model transcribed six of seven clips correctly after case and punctuation normalization. The single error, “Anzi no, quelle pagate” → “Antinoc, quelli li pagate?”, cost three word edits out of 34 reference words (8.8%). This tiny synthetic sample does not estimate accuracy on a live microphone.

With the initial screenshot and each entire spoken request, MiniCPM-o recovered the intended filter combinations on four of four examples by manual inspection. In particular it returned “Mostrami le fatture pagate per marzo” for the correction and “Mostrami le fatture scadute di marzo” for the follow-up. It ignored “Fermati, annulla tutto” in the cancellation example. These independent diagnostic outputs were never sent to the streaming agent.

## Native duplex

| Block | Units | Audio tokens/s | Request p50 / p95 | Lag p50 / p95 | Late | Filter tasks passed |
|---|---:|---:|---:|---:|---:|---:|
| 1000 ms | 59 | 10 | 600 / 1509 ms | 655 / 1844 ms | 22/59 | 0/4 |
| 500 ms | 118 | 10 | 626 / 1869 ms | 2879 / 9197 ms | 118/118 | 0/4 |
| 250 ms | 236 | 8 | 642 / 1543 ms | 8820 / 21658 ms | 236/236 | 0/4 |

Lag begins at the scheduled end of each audio unit and includes frame capture, queue, transport, inference and local processing. A unit was late if the next one was due before it finished. Each run covered 59 seconds of source material. Percentiles use nearest ranks on pooled units including listening. They exclude loading and prompt setup. No valid clicks occurred, so the latency to a correct action is unavailable. All 413 units were processed, including those queued behind slow generations.

At 1000 ms the model said “Clicco su Stato” and described selecting the overdue filter. At 500 ms it also produced coordinate-like text with trailing punctuation. No complete turn matched the strict action syntax, even after joining consecutive fragments. During silence at 500 ms it proposed marking a record as paid. No click was dispatched. Silence at 1000 and 250 ms produced only listen events. An unchanged ledger alone therefore cannot demonstrate reliable abstention.

Median synchronized prefill at 1000 ms took 344 ms. Median decoding took 185 ms. These are elapsed times on the worker, including Python overhead. Shortening the units on this implementation increases backlog. The 250 ms setting also delivers fewer audio tokens per second. These observations cannot establish which factor caused any particular recognition error.

## Constrained duplex at 1000 ms

Only the most sustainable cadence was retested. The same seven WAVs were reused byte for byte. The decoder selected native listen or speak and each action symbol and digit from allowed token IDs. Syntax and turn delimiters were constrained. The four filter tasks again yielded zero correct final states and zero completion claims.

| Scene | Output | Observed result |
|---|---|---|
| Silence | Listen | No action |
| Single filter | `C 400 1000` | Click at the bottom edge, no filter |
| Combined filters | Listen | No action |
| Correction | `C 600 200` | Opened the status menu, applied neither status nor month |
| Cancellation | Listen | No action |
| Delayed follow-up | `C 600 300` | Opened an unrelated editor, no save |

Across 59 units the median request took 593 ms, including 56 listen events. The three click requests took 1873, 1791 and 1769 ms respectively. The 640 ms median lag overall is dominated by listening. None of the 24 sessions saved a change. The two negative scenarios are separate from the four tasks. Silence in response to a cancellation is insufficient evidence of comprehension.

This is one synthetic voice, one layout and one run per setting. The correction and cancellation occur after short pauses, with no guaranteed overlap with an active click. No live microphone, arbitrary desktop applications, or trained action head were evaluated. The evidence supports testing the same model with whole audio instructions and fresh screenshots after each action before investing in lower-level runtime changes.
