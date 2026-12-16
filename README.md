# QwenDive

**QwenDive is an experimental C++/CUDA inference runtime for NVIDIA GB10.** A Mac streams microphone audio and screen images to a DGX Spark. While one model generates a response, the runtime continues encoding both inputs and can cancel a stale decision before publication.

**Reliable desktop control is still open.** In [a Spark Flow replay](results/sync.md#reading-versus-acting-on-spark-flow), Venus read “Approve” in conversation mode. In a separate control session it replied “Click it.” without producing a clickable position.

![Mac capture and SSH transport feed separate speech and vision encoders, then one ordered decoder on GB10.](assets/architecture.svg)

[Italiano](docs/italiano.md) · [Install](docs/setup.md) · [Native code](native/) · [Design](docs/design.md) · [Fidelity suite](docs/fidelity.md) · [Measurements](results/README.md)

## What we built

- [Media pipeline](native/media.h) — 20 ms PCM packets, speech updates every 100 ms and up to five changed screen images per second. Audio goes directly to [Realtime-Venus-Omni](https://huggingface.co/inclusionAI/Realtime-Venus/tree/4446d79ab89d0fbe8e1ded7ef69bce8183bfcad7). We use no transcript, spoken keyword rules or app-specific selectors.
- [Scheduler](native/session.h) — separate GPU streams process speech and images while a single writer commits model history. A new voice onset can interrupt generation. A changed screen can invalidate a pending click.
- [Decoder](native/language.h) — fixed-size KV storage, FlashAttention and [custom CUDA kernels](native/venus_mlp.cu) for single-token feed-forward layers. The worker uses LibTorch. [Python](desktop.py) and [Swift](mac/desktop.swift) handle the Mac session and interface.

The client, transport and replay tools can carry over to another model. The [encoder graphs, token conventions and decoder](docs/design.md#what-carries-over-to-another-model) need a model-specific adapter.

## What the tests establish

Run `python3 -m native.diagnostics.suite` to [rescore saved experiments](docs/fidelity.md) offline and see which comparisons are still missing.

| Evidence | Result |
|---|---|
| [Complete generation](results/n2.md) | 401 of 405 choices matched on fixed prefixes. In free generation, all 18 replies preserved the requested fact but differed in wording or punctuation. |
| [Fixed decoder history](results/n1.md) | Same first-token winner at 172/172 one-second decisions across four cache reductions. Each decoder received the original embeddings and token history. |
| [Native vs. upstream BF16](results/fidelity.md) | Both returned the expected fact on nine synthetic questions repeated twice across four cache reductions. Turn endings differed on 10 of 18 answers. |
| [Timing and cancellation](results/sync.md) | Identical text at 74 decision boundaries across three delivery schedules. Three interruption tests discarded pending proposals. |
| [Kernel experiment](results/native.md#whole-model-with-serial-input) | Custom FP8 kernels cut a serial replay from 25.87 to 23.81 s. PyTorch FP8 finished in 21.46 s. |
| [A live Mac failure](results/sync.md#long-conversations) | All 829 audio updates were acknowledged. No text arrived in the last 65.9 seconds. |
| [Reading and pointing](results/density.md) | 14 of 15 answers contained the correct number. None of the follow-ups produced a complete point. |
| [Acting in Studio](results/runtime.md#what-the-app-actually-did) | The scripted executor passed five checks. Venus completed zero of five requests in the native run. |

We reused synthetic voices and layouts to tune the runtime. These are separate development tests. Accuracy on unfamiliar applications and speakers is unknown.

## Run it

On a [provisioned Mac and Spark](docs/setup.md#native-mac-session), run `./demo.command sync`. **Conversazione · 1 s** is read-only. The decoder sees the latest image each second and can miss brief changes. Stop sharing to select **Controllo Mac · Sincronizzato**. Each real click or field edit requires approval. The entire selected display and microphone audio reach the Spark.

Without a GPU, open [Studio](fixtures/studio/index.html) locally. **Play demo** runs a script with no model.

[OpenAI Skydive](https://openai.com/index/meet-skydive/) motivates the work. Matching its capabilities remains a research goal. The [next test](docs/design.md#the-next-test) requires the model to act on the right target and verify the outcome on unseen software.
