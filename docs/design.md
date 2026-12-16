# What the runtime controls

[Home](../README.md) · [Native implementation](../native/README.md) · [Measurements](../results/README.md)

## Follow one interruption

1. The [Mac](../desktop.py) sends 320 mono PCM16 samples every 20 ms, including silence. Changed frames arrive as PNGs over the same private [SSH connection](../realtime/link.py). Sequence numbers identify the frame and audio block.
2. On GB10, separate [C++ workers](../native/session.h) encode speech and images while the decoder runs. The [speech encoder](../native/media.h) revises the uncommitted audio every 100 ms as more samples arrive. The decoder uses the final version at its next decision.
3. One writer owns the [language KV cache](../native/language.h). It saves the position and repetition history before generating. Publication waits for a further 100 ms of input so that a new acoustic onset can invalidate the result. A newer frame also invalidates a proposed control. On cancellation the writer rolls back the generated tokens and closes the unit with LISTEN, retaining the media.
4. The [Mac panel](../mac/desktop.swift) rejects stale proposals again before execution. Conversation mode accepts only captions. Control mode requires confirmation. The user can still approve a wrong coordinate.

This protects against *some* stale output. The acoustic detector measures energy. It cannot distinguish an interruption from background speech. A change after the final check can still make a click unsafe. The [cancellation tests](../results/sync.md#interruption-checks) cover three controlled cases.

## One second through the scheduler

![The reference scheduler receives 20 ms packets, encodes speech every 100 ms and selects an image at 500 ms.](../assets/timing.svg)

In an [offline test of the Python reference scheduler](../tests/test_flow.py), a banner appeared at 200 ms and disappeared at 400 ms. All three images reached the scheduler. At 500 ms the decoder saw only the page without the banner. Reproduce with `.venv/bin/python -m unittest tests.test_flow.FlowTests.test_transient_frame_and_speech_gate`.

The native profiles make different trade-offs. The 500 ms conversation worker keeps up to three changed frames per decision. The 1 s worker uses the most recent image and gives the speech encoder more context. This changes the visual history, acoustic embeddings and number of decoding opportunities together. [Our replay](../results/sync.md#long-conversations) cannot isolate their individual effects.

## What carries over to another model?

The Mac client, transport, timing probes, fixture generation and scoring can be reused. Venus exposes speech embeddings, visual features, listen tokens and decoder state. Its [conversion code](../native/export.py), token conventions, tensor sizes, KV layout and [CUDA projections](../native/venus_mlp.cu) are model-specific. Another model needs an adapter and a new comparison with its reference implementation.

The [kernel experiment](../results/native.md#whole-model-with-serial-input) illustrates why we measure complete runs. Custom FP8 weight kernels reduced one serial replay from 25.87 to 23.81 seconds. A PyTorch FP8 path that also covered prefill took 21.46 seconds. None of these timings measures a user's wait for a correct click.

## Research context

[OpenAI's Skydive report](https://openai.com/index/meet-skydive/) motivated the same-model comparison. We have no access to the private scheduler or a head-to-head measurement against GPT‑6.1 Terra. [Freefall](https://github.com/walidboulanouar/freefall#how-it-works) uses partial transcripts. [Open Skydive's voice controller](https://github.com/Valen-Team/open-skydive/blob/main/desktop/voice-flow.mjs) also uses language-specific patterns for early execution. Our Venus worker takes audio directly. The host checks command syntax and freshness, leaving language interpretation to Venus. This choice also exposes the model's mistakes.

## The next test

Freeze the checkpoint, prompts, schedule and scoring rules before collecting new examples. Reserve unfamiliar apps, speakers and layouts for evaluation. Keep related screenshots in the same split. A screen used to choose a configuration belongs to development from then on.

- Ask the model to read a label, point to it, activate it in a disposable copy and verify the resulting state. Record the first failed step. Include missing targets, corrections and unrelated conversation.
- Score the intended state change and absence of extra changes using an independent check. Keep silence, incorrect actions, rejected proposals and timeouts in the denominator. Report human intervention separately.
- Measure time from the end of speech or appearance of a target to the first **correct** effect. Report completion rate alongside latency. Repeat with the same model and different scheduling policies.

This evaluation is still outstanding. The existing replays are development tests.
