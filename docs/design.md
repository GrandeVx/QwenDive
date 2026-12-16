# What the runtime buys us

[Home](../README.md) · [Implementation notes](../realtime/README.md) · [Evidence](../results/README.md)

The system has to keep receiving audio during a long GPU operation, notice a screen change, and avoid showing an obsolete answer when the speaker interrupts. Each of those is independently testable. Whether the answer is correct and whether the model can locate a button are additional questions.

## One second through the scheduler

Continuous capture, continuous encoding and continuous access to the resulting evidence are different properties. [The offline test](../tests/test_flow.py) drives the real `Lane`, `AudioPackets`, `AudioUnit` and `TurnGate` with synthetic data. Stand-ins replace GPU work. Time below is input time. The test makes no claims about GPU latency or what Venus understands.

| Input time | What the server receives | What reaches the language history |
|---|---|---|
| 0 ms | Frame 1 shows a page. Loud PCM starts. | A unit opens. |
| 200 ms | Frame 2 shows a banner on that page. | The banner is eligible to replace the pending view. |
| 400 ms | Frame 3 shows the original page again. | Frame 3 supersedes frame 2. |
| 500 ms | The first 25 audio packets are complete. Silence begins. | Five acoustic steps and frame 3. The host forces listening. |
| 1000 ms | Another 25 packets complete. The page is unchanged. | Five more steps and a detail pass on frame 3. The model may now generate. |

Run from the repository root with `.venv/bin/python -m unittest -v tests.test_flow.FlowTests.test_transient_frame_and_speech_gate`.

The same trade-off shows up in the [16-second Flow replay on GB10](../results/flow.md). The client offered 80 distinct images. The writer selected 32 observations for 32 units. An encoder can spend time on a frame that never reaches the language history. Replacing PNG over SSH with a video codec could reduce transport cost. The selection policy would still discard the banner in this test.

## What the runtime decides today

The [client](../desktop.py) and [server](../realtime/duplex.py) detect acoustic energy, with 60 ms for onset and 160 ms for release. They never compare recognized words against instructions. A new onset can cancel an unpublished answer. At a forced-listen boundary the [adapter](../realtime/venus_stream.py) feeds the listening markers directly, skipping output sampling. The [Live HD retry policy](../realtime/README.md#live-hd) can also bias the speak token after repeated silence. These are engineering choices that affect behavior. The model has partial control over turn taking today.

The research target is to let the model judge whether a remark is directed at it, whether a previous instruction still applies and whether a change on screen calls for action. The host must retain explicit stop controls, permission checks, bounded queues and rejection of obsolete actions. Validating the shape of an output command is separate from inferring intent from speech.

Two experiments can isolate the remaining limits while keeping execution disabled.

1. **Visual continuity.** Vary the onset and duration of a brief visual event relative to the 500 ms boundary. Compare the current policy with a bounded sequence of timestamped observations. Measure capture, encoder completion, inclusion in context, recall, frame age and queue growth separately. Venus places vision before audio within a unit. Retaining more observations may require changing the adapter or using a checkpoint trained for interleaved streams.
2. **Turn ownership.** Compare forced listening with a profile that samples the model’s own listen or speak choice at each boundary. Replay continued speech, incidental remarks, corrections and silent screen changes. Count premature replies, missed cues, obsolete responses and interruption delay. This tests the gate independently of the visual sampling rate.

## Separating runtime progress from model progress

[OpenAI's Skydive comparison](https://openai.com/index/meet-skydive/) holds GPT‑6.1 Terra fixed across two computer-use implementations. We can apply the same principle locally. [Freefall](https://github.com/walidboulanouar/freefall#how-it-works) provides a useful comparison at the application level, where partial transcripts, planning and fast decisions are separate responsibilities. Our experiments also reach inside the model runtime to control when speech and vision enter the decoder and which work survives an interruption.

The next end-to-end test should time a target from the first rendered frame in which it appears to the first correct click. Vary its position and onset, include no-target trials and interrupt some requests while a click is pending. Report latency percentiles for hits alongside misses, unintended clicks and obsolete actions. Our [earlier pointer timings](../results/incremental.md) stop at a prediction. Our [Studio replay](../results/studio.md) applies commands after a fixed recording. Neither measures this full interval.

Run the same inputs twice with one checkpoint and different scheduling policies to isolate runtime changes. Then hold the runtime and task set as stable as the adapters allow and change the checkpoint. A future model should improve grounding, correction handling and task completion while retaining responsiveness. The current evidence cannot quantify the gap to Terra on those tasks.

## Follow one interruption

1. A Mac callback supplies 320 mono PCM16 samples every 20 ms at 16 kHz. [Activity](../realtime/duplex.py) marks an onset after three energetic frames and releases after eight quiet frames. It knows nothing about commands. A bystander's voice can interrupt a useful reply.
2. [Session](../desktop.py) keeps ordered audio and a current image. [Link](../realtime/link.py) sends changed PNGs and audio over one SSH connection. Sequence numbers and session IDs catch mismatched replies. A hash avoids resending identical PNG bytes. Full frames can still occupy the channel while audio waits.
3. [The service](../realtime/service.py) accepts a single conversation. [Lane](../realtime/pipeline.py) schedules two encoders independently. It combines five audio packets for a 100 ms encoder call. Video can replace an uncommitted observation. One thread owns language history. At a 500 ms boundary it pins an eligible image and commits a unit in the checkpoint's multimodal order.
4. [The Venus adapter](../realtime/venus_stream.py) keeps speech state, a bounded four-entry cache of visual embeddings and one active causal context. A changed image can invalidate provisional language work. On a new speech revision the writer can abandon unpublished generation and rewind the open unit. An in-flight GPU kernel still has to finish. Already published text cannot be recalled.
5. The client suppresses outdated results. [Studio](../studio.py) compares a fresh screenshot digest and current voice revision with the proposed command, then asks the isolated [WebKit bridge](../mac/web_fixture.swift) to execute it. Pointer and caption overlays are outside the model viewport. The bridge never gives the model a DOM tree. The page uses ordinary hit testing at the proposed pixel. A bad prediction can still land on a valid but unintended button.

## How much does it see?

Desktop capture caps the longer edge at 1280 pixels. Studio uses a 960 × 550 viewport. Live profiles ordinarily use a 64-token overview. The first decision after a qualifying speech pause can request an overview and up to four tiles from the same PNG. The processor determines the grid. A 1280 × 720 frame typically gives 256 tokens on that detail pass. The [1024-token test](../results/density.md) used a separate offline path. It measured a cold median 1943.4 ms vision pass, compared with 727.4 ms for 1280 × 720 at 256 tokens. Neither configuration produced a usable point in that study.

Memory is bounded. An embedding cache accelerates repeated pixels. The language history preserves a sequence of observations and audio while they fit in the context. A pinned Mac note is local UI state. None of these guarantees later recall, and the worker clears conversation state between sessions.

## Model choice

- **Qwen4-35B-A3B-NVFP4 with local STT** gave us useful controls for visual actions and editable transcripts. It remains a separate branch of the experiments. A revised transcript can invalidate its text prefix. [Replays](../results/speech-prefill.md) isolate that cost.
- **MiniCPM-o 4.5** accepted native audio. It understood several whole utterances in isolation, then failed all eight complete filtering trials in [the conversational study](../results/conversation.md).
- **Realtime-Venus-Omni** exposes native speech and vision processing, listening markers and cache state that we can inspect and schedule. This lets us measure overlapping work, rollback and visual detail without retraining. The live path is English-first, uses BF16 and emits captions. It has weak coordinate following, occasional silence and inconsistent turn endings. These tests do not establish a general model ranking.

## Where native code helps

Our [first native backend experiment](../native/README.md) isolates the dominant projection work. The native entry point takes borrowed device pointers and the active CUDA stream. The existing model adapter owns tensor lifetimes and handles other shapes. This keeps both backends available on the same weights and lets the test replace all 36 feed-forward blocks between sessions. [Measurements](../results/native.md) show that the fastest single-token implementation and the fastest full replay can differ.

The Swift client handles windowing and screen capture. Python owns the Mac controller and the reference backend. The optional [native runtime](../native/README.md) runs a separate C++ executable for each SSH connection. The C++ process owns all inference queues, PCM and PNG preprocessing, the two GPU encoders, token choice, causal history and cancellation. Frozen TorchScript graphs provide the encoder operations. LibTorch supplies ATen tensor operations and FlashAttention. The custom CUDA kernels handle the single-vector MLP. [Full-session tests](../results/runtime.md) check the packet boundary and model output separately. The older HyperFlare patches target the separate Qwen runtime.

| Observation | Engineering decision | Next controlled test |
|---|---|---|
| [One warm GPU trace](../results/gb10.md) attributed 531 ms of 603 ms wall time to matrix multiplication activity | Keep the scheduler readable while measuring host cost separately | Record p50/p95 for PNG conversion, base64, SSH write blocking, audio callback jitter and GPU queue time on the same input |
| [20 ms encoder calls](../results/audio-encoder.md) used 472.3 ms of work per second of audio versus 97.4 ms at 100 ms with similar first-token availability | Keep 20 ms capture and 100 ms encoder calls | Compare a native PCM ring buffer against Python only if callback or copy time is measurable under load |
| [Changed screens](../results/flow.md) triggered repeated prefix rewrites | Pin observations at the decision boundary and limit speculative writes | Try binary framing and bounded video chunks. Track audio delay, frame age and lost short-lived controls |
| [FP8](../results/venus-precision.md) improved a short replay. NVFP4 lost three checks. CUDA Graphs had little median benefit in a separate test | Keep BF16 as a behavioral baseline | Alternate precision order across sessions. Score silence, late replies and incorrect actions as well as tokens per second |
| The model can read digits and miss their location | Test format compliance separately from spatial error | Randomize targets, sizes, fonts and distractors. Count valid replies, hits, wrong-control clicks, abstentions and stale actions independently |

A C or C++ extension is justified when a measured host bottleneck survives a simpler change and the same replay improves. Rewriting the transport cannot remove the checkpoint's decision interval. Changing that interval also changes the model inputs and requires new quality controls.

## Bringing up another model

Keep the launcher, fictional pages, replay media and transport where possible. Replace the factory in [service.py](../realtime/service.py) and the model-specific parts of [venus.py](../realtime/venus.py), the streaming adapter and container mounts. Negotiate the actual sample rate, visual limit and packet cadence. Current progressive clients assume 640-byte packets and five packets per encoder step. The scheduler assumes five steps per unit. Generalize those constants before using an incompatible checkpoint.

Start with deterministic media and a reference decoder. Check cache equivalence across resets, image changes, window shifts and interruptions. Then replay a moving screen with speech at wall-clock speed. Measure last voiced sample to first useful text, turn completion, invalid commands, false actions during silence and the fraction of tasks actually completed. Retain every timeout and wrong action in the denominator. Only then try live speech.
