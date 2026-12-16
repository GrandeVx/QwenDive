# Venus inference fidelity suite · v1

[Project](../README.md) · [Offline scorer](../native/diagnostics/suite.py) · [Measurements](../results/README.md)

**What does a faster runtime lose on a case the original model could solve?** Compare upstream Venus BF16 with one native variant at a time. Report both absolute task success and the individual cases lost or recovered. Two silent engines can agree perfectly.

## Run the development checks

From the repository root, with Python 3.9 or later, run

```sh
python3 -m native.diagnostics.suite
```

This reads checked-in synthetic evidence. It requires no GPU, model, microphone or network. A zero exit means the scorer could read and evaluate the samples. It makes no release decision. To rescore new evidence with the same layout, replace any input with `--logits DIR`, `--dialogue FILE` or `--density FILE`. Pass `--n1 FILE` and optionally `--n2 FILE` with a custom dialogue to include its fixed-history and complete-token probes. We check the media digest, forced decisions and reference eviction steps. Check the reported source paths for the remaining inputs.

| Level | Evidence available today | Missing experiment |
|---|---|---|
| Numerical | [Short histories](../results/logits.md) and [N1](../results/n1.md) across four cache reductions with the same inputs and generated IDs. | Isolate cache rotation, precision and kernel effects. |
| Perceptual | [Encoder substitutions](../native/diagnostics/probe.cpp) on those histories. [Read and point](../results/density.md) across five visual budgets. | Paired acoustic and visual stress tests on unseen inputs. |
| Conversational | [172 seconds](../results/fidelity.md) of free generation. Nine visible questions repeated twice. | Recall after the relevant screen disappears, corrections and interruptions. |
| Operational | [Studio](../results/runtime.md#what-the-app-actually-did) has separate model and scripted executor checks. | Both engines performing the same tasks with an independent check of effects. |

### Reading the output

- `numerical_ms` compares the C++ decoder with upstream using the original embeddings and generated IDs. First differences use one-based steps within each scene. The 500 ms and 1,000 ms histories are different experiments.
- `tokens` compares [all N2 choices](../results/n2.md) at a fixed prefix, then reports independent generation with two repetition policies. An exact match measures wording, including punctuation.
- `substitutions_ms` counts changes to that C++ winner. `vision` or `audio` replaces one upstream encoder. `audio_cadence` switches upstream speech to 100 ms updates. `audio_at_100ms` then replaces that encoder at fixed cadence. The other input stays upstream. These are the [original diagnostic arms](../results/logits.md), predating the [revisable audio worker](../results/revision.md).
- `lost` and `restored` count switches away from and back to the upstream winner. `different_mismatch` counts a switch between two other tokens. At 500 ms, vision lost two matches and restored one. Changing the audio encoder at fixed 100 ms lost two, restored two and changed one mismatch. A matching token can still lead to an incorrect answer.
- `visible_dialogue` lists question start steps by completion outcome. Completion requires visible text and exactly one end marker at or after the last fragment. `completion_retention` is the fraction of finished BF16 windows that also finished on the native side. It is null if BF16 finished none. Factual accuracy needs separate review. Forced decisions stay out of agreement. The first cache reduction on either side starts the second interval.
- `density_follow_up` rescores 15 read-then-point trials from the reference implementation. A correct number, a finished reading, a valid point and a point inside the target are separate counts. This provides a single-model baseline. `unmeasured` lists the main gaps.

## Paired protocols

N1 and N2 have run on development data. P1 through O1 remain proposed extensions. Keep the current fixtures in development. Freeze inputs, grading and stop conditions before using a held-out set. Keep related speakers, screens and app layouts in one split. Use synthetic data or explicitly consented recordings. Keep raw media outside Git.

| ID | Input and control | Primary check |
|---|---|---|
| N1 | Replay the same 172 s with upstream prefill embeddings and **every** generated ID, including empty chunks and terminators. Force removal of exactly the same complete units while retaining the prefix. | Compare at every decision, including five steps either side of each reduction. Save first differing ID, top two scores, SPEAK–LISTEN gap and cache length. |
| N2 | Replay every BF16 choice on the same prefix. Then let each decoder generate independently with the same media embeddings. | Compare raw winners, policy choices, committed IDs, answer text and turn endings. Exclude forced steps and mechanical closures. |
| P1 | Repeat N1 swapping only vision, only speech, then both. For speech also match the 100 ms cadence. | Log relative embedding error and each switch by step. Separate drift already present in N1. |
| P2 | Move one short label among unfamiliar layouts and replace its value. Vary one factor at a time across text size, voice, background noise and display duration. Include a missing label and silent clips. | Was the target present in a committed image? Score exact readings, silence on questions, and false actions on idle clips separately. |
| C1 | One uninterrupted 10-minute session. Show a unique value for five seconds, hide it, show an unrelated screen and ask after 15, 60 and 180 seconds. Use a fresh value for each delay. | Score hidden recall against the original value. Pair with a visible control and a run where the value was never shown. Record whether the supporting unit was still cached. |
| C2 | Extend to 30 minutes. Include changed values, a corrected request, background speech, a second instruction during output and a cancellation. | Record obsolete answers, dropped turns, extra actions, recovery time and success by elapsed time. Compare an uninterrupted run with fresh sessions on the same local tasks. |
| O1 | In a disposable app, ask to read, point, edit a field, save and verify. Randomize layouts. Repeat with the target missing and with cancellation before saving. | Check each point against hidden bounds and compare the final state and mutation log against the allowed changes. Count wrong and extra edits even if later undone. |

For N1, first verify the input hashes, token sequence, removal spans and cache positions. Abort that comparison at the first mismatch in the supplied history. The [short probe](../native/diagnostics/probe.cpp) stops at eviction. The [N1 probe](../native/diagnostics/n1.cpp) validates each reduction against the reference. In free conversation each engine keeps its own history. After different actions in O1, replay from the last shared screen to isolate the first divergence. The evaluator alone may access expected values, geometry and app state.

## Decision rule

1. **Validate the pair.** Record case and split, seed, source revision, checkpoint and weight hashes, hardware, precision, prompt IDs, input digest, selected frames, cadence, generation settings, cache policy and the one intended change. Keep model errors and timeouts in the task denominator. Missing telemetry or an incompatible pair invalidates the comparison.
2. **Count outcomes.** For each level and condition report both succeed, BF16 only, native only and both fail, with case IDs. Retention is both succeed divided by all BF16 successes. If BF16 never succeeds, retention is undefined. Report absolute success on all attempted cases. For open answers use blinded review against a frozen rubric.
3. **Check latency on the same work.** Run paced trials separately from numerical replay. Measure from the final voiced sample or visual event to the first correct observable effect. Report p50/p95 on joint successes, sample count, timeouts, failure rate and human approvals. Repeat baseline against itself to measure variability.
4. **Review regressions before promotion.** Block on an unauthorized effect or an action committed after cancellation. Reproduce each new loss against the unchanged baseline. Keep changes experimental while losses are unexplained or required cases are missing. Set numerical tolerances and minimum sample sizes from independent baseline repeats before evaluating a candidate. No aggregate score trades accuracy for speed.
