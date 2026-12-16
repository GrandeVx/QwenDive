# When Venus hears a question and stays silent

December 16, 2026 · DGX Spark GB10 · [Native Mac control](../native/README.md) · [Synthetic traces](logits/)

Venus can select `SPEAK` without producing a word. The native runtime also changes some of its preferences. This replay measures both effects. It cannot reconstruct a private desktop session, which records timing and counters only.

## What reached the output

Two static 1220 × 740 screens, one English synthetic voice and three questions per screen. Each scene starts a new session with a second of silence. Each utterance adds another half second of silence before speech, with at least three seconds of quiet afterward. The [fixture generator](../native/diagnostics/fixtures.py) uses macOS Samantha at 160 words per minute. The same PNG and 16 kHz PCM bytes went to both engines. Both used the [Mac control prompt](../native/actions.txt) and a 16-token generation limit. No action executor, microphone or wall-clock preemption was involved.

| Free generation, 500 ms decisions | Raw LISTEN | Raw SPEAK | Other top token | SPEAK with empty output | Blocks with nonempty text |
|---|---:|---:|---:|---:|---:|
| Original Venus BF16 | 26 | 47 | 1 | 37 | 10 |
| Native actions worker | 55 | 17 | 2 | 7 | 11 |

These are 74 decisions per engine. A nonempty string can be a fragment, a proposed command or a special marker such as `<think>`. A blank block may end a turn. In the original hotel replay, 22 blocks consisted of `SPEAK`, chunk end and unit end alone. The raw top token is measured before decoding rules. Upstream can replace a listen choice mid-turn, whereas the autonomous worker permits it. The native worker also constrains coordinates after an action prefix.

- **Hotels.** Both engines emitted “Click the 'Hotel Luna' button.” in the first 500 ms of silence. Their text diverged at step 3. At step 7, after “What is written in the search bar?”, the reference read “Hotels in Rome”. Native proposed `WRITE|100|300|Hotel Luna`. The latter subsequently named the first hotel correctly. Neither gave a useful description of the screen in response to the second question.
- **Channel.** Text diverged in the first silent block. Original Venus repeated `TYPE|Ocean Studio` five times. Native initially suggested searching, then answered with 742 subscribers, Ocean Studio and 12 videos in the corresponding windows.

Once generated tokens differ, the histories differ. These totals describe behavior and cannot attribute a change to any one component.

## Identical histories

The [reference run](../native/diagnostics/reference.py) checked the installed prompt IDs, captured the upstream prefill embeddings and saved every generated ID, including turn and unit boundaries. The [C++ probe](../native/diagnostics/probe.cpp) fed those same IDs back after each block regardless of its prediction. No history eviction occurred. This keeps the token history fixed while changing selected embeddings or decoder math.

Each row below compares the raw vocabulary winner against the original. The gap is the logit for `SPEAK` minus the logit for `LISTEN`. MAE is the mean absolute difference between gaps in logit units. A third token can beat both. These values are uncalibrated.

| C++ replay at 500 ms | Changed / 74 | SPEAK → LISTEN | LISTEN → SPEAK | Gap MAE |
|---|---:|---:|---:|---:|
| Original vision and audio | 4 | 3 | 0 | 0.429 |
| Native vision only | 5 | 3 | 0 | 0.629 |
| Native 100 ms audio only | 9 | 5 | 1 | 1.182 |
| Both native encoders | 11 | 8 | 0 | 1.381 |

With both native encoders, the first raw differences occurred at step 9 for hotels and step 3 for the channel. Of the eight switches to listening, three replaced blocks with no text. The other five replaced one `TYPE|Paris` and four `TYPE|Ocean Studio` proposals. There is no evidence here of a correct answer lost from those eight switches. The decoder-only row combines FP8 MLP weights, kernels, prefill grouping and numerical precision. The vision path uses a fixed 602 × 336 grid. Both keep 64 visual tokens per image.

### Isolating audio cadence

A fifth replay used the [original speech processor at 100 ms](../native/diagnostics/audio.py). It grouped five upstream speech embeddings into each 500 ms decision, keeping the original image, C++ decoder and generated history fixed.

- Switching only upstream audio from 500 ms to 100 ms changed **8/74** first-token winners (arms 0 and 4).
- Swapping upstream for native audio at the same 100 ms cadence changed **5/74** winners (arms 4 and 2, gap MAE 0.385). These sets can overlap. They cannot be added to attribute the 11 differences above.
- Mean relative feature distance was **0.01316** for native versus upstream 100 ms audio and **0.47257** for native 100 ms versus upstream 500 ms. Each unit contributes the norm of the embedding difference divided by the upstream embedding norm. This is a representation distance, with no direct interpretation as recognition error.

The next experiment should keep the 100 ms stream, recompute the recent audio with more right context at the decision boundary and compare answer quality and latency. Changing how often the encoder sees future samples changes its output even within the upstream implementation. A blanket boost to speech would also encourage unrequested actions during silence.

### Cadence control

With **1000 ms** upstream units, only 1 of 37 raw winners differed with both native encoders (gap MAE 0.467). The original produced six nonempty blocks, including an offer to count subscribers without the number. That run has a different history and fewer decision points. There is no deployed one-second actions profile.

## Reproduce

From the repository root on a Mac with both [reference](../docs/setup.md) and [native](../native/README.md) assets installed on the Spark:

```sh
# Inspect the recorded experiment offline with the Python standard library
python3 -m native.diagnostics.report results/logits

# Generate new test media, compile temporary probes and replay on the Spark
bash native/diagnostics/run.sh
```

The runner takes the native session lock and uses read-only model mounts. It retains synthetic media and JSONL under a fresh local directory in `results/web`. Intermediate embeddings and binaries stay on the Spark in a temporary directory removed on exit. The diagnostic flag is absent from production builds. Voice and font versions may affect new inputs.

Step IDs are one-based. The question spans in `media` are zero-based, half-open intervals in 500 ms units, including padding. Files without a suffix after the cadence contain original outputs, `-paired` contains teacher-forced rows and `-free` contains the actual native worker's independent output. Arm numbers 0–3 follow the main table. Arm 4 was run separately on the same captured histories and appended to the paired files. Only those rows in this recording have the additional `short_l2` field. Arm 4 uses upstream speech at 100 ms. The raw IDs for listen and speak are 151705 and 151706.
