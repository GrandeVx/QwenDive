# Does the native worker preserve Venus across a long session?

16 December 2026 · DGX Spark GB10 · [Paired outputs](fidelity.json) · [Native replay](../native/diagnostics/fidelity.py) · [BF16 replay](../native/diagnostics/fidelity_reference.py)

**Both engines returned the expected fact and a turn end in all 18 question windows. The native worker ended 10 answers earlier on the media clock.** This is a manual reading of nine familiar questions asked twice. Both engines crossed four cache reductions. We found no lost answer on this particular input. The [live Mac failure](sync.md#long-conversations) remains unexplained.

For example, when asked what was on screen, the native reply was “The screen shows Hotels in Rome”. BF16 also listed the three hotels. In the second pass BF16 repeated “Olivia Green” in a single answer. We counted a correct fact once even when repeated. This narrow check misses differences in detail, wording and repetition.

| Paired observations | Steps 1–99 | Steps 100–172 |
|---|---:|---:|
| Unforced decisions | 84 | 64 |
| Same listen flag | 73 / 84 | 56 / 64 |
| Same turn-end flag | 74 / 84 | 54 / 64 |
| Both produced text when at least one did | 15 / 26 | 6 / 14 |
| Identical nonempty fragment | 1 / 26 | 0 / 14 |

We excluded four initial listening steps and 20 voice rollbacks. The first text difference was a period at second 7. The first listen disagreement came at second 36, well before any cache reduction. BF16 reduced its context at seconds 100, 120, 139 and 159. The native worker did so at 101, 121, 140 and 160. Independent token histories can cross the same limit at different times. The intervals contain different questions and few active steps, so the counts cannot establish a trend.

## What we held fixed

We used the [pinned Venus checkpoint](../docs/setup.md), the same system token IDs for “Streaming Omni Conversation.”, greedy decoding with a 16-token budget, one selected frame per second, 64 image tokens, ten audio tokens and an 8,000-token cache threshold. Both implementations discard whole units toward 6,500 tokens. We changed the upstream low watermark from its default 6,000 for this experiment only.

One synthetic English voice asks nine questions on four fictional screens. We repeat the 86-second sequence once without resetting either session. The correct facts, in order, are 742 subscribers, Ocean Studio, 12 videos, “Hotels in Rome”, a hotel search in Rome, Hotel Luna, Olivia Green, Maya Reed and Sarah White. All the facts are visible at answer time. A model can pass without recalling a single earlier turn.

1. The installed native worker consumes 20 ms PCM packets, updates speech every 100 ms and decides every second. The replay supplies 100 ms of lookahead. We record the actual image ID at each commit, including the moving counter, and check the native KV length after every unit.
2. The upstream Python duplex implementation receives those exact PNGs and PCM samples in one-second units. It runs its own encoders and generates its own history. We replay the native startup and rollback decisions as forced listening and exclude them from agreement. This conditions the comparison on the native scheduler.
3. For each question we concatenate all fragments in its nine-second window, preserving spaces and split words. In the JSON, steps are one-based and fragment and end offsets are zero-based relative to each window. Exact text includes punctuation. Active steps are those with text from either engine. The first cache reduction in either engine starts the second comparison interval.

## What this leaves open

The [short paired probe](logits.md) replayed upstream tokens and embeddings in C++. Even with both upstream encoders, 4 of 74 raw first-token winners differed at 500 ms. That probe [stops at eviction](../native/diagnostics/probe.cpp). The long free run includes differences in audio cadence, preprocessing, numeric precision, decoding rules and generated history. It cannot attribute a change to any one component.

To isolate drift, force the same upstream tokens and removal boundaries in both decoders across multiple reductions. Compare the first differing token, top-token agreement and the SPEAK–LISTEN logit gap immediately before and after each reduction. Repeat with each native encoder substituted separately. For memory, change the facts in the second pass and ask about an earlier, hidden screen. For control, pair each reading with a pointing request and a verified action. Keep silence and extra actions in the score.

## Reproduce

On a [provisioned Mac and Spark](../docs/setup.md#native-mac-session) with the one-second dialogue worker installed and the GPU idle, run from the project root.

```sh
bash native/diagnostics/fidelity.sh
```

This uses macOS synthetic speech and no microphone, screen capture or executor. It runs the workers sequentially and keeps inputs, both traces and `comparison.json` in a new ignored directory under `results/web/`. The digest covers PCM, the forced-listening mask and PNGs in step order. To rescore, run `.venv/bin/python -m native.diagnostics.fidelity DIRECTORY` with that directory. The run measures behavior under replay. Its clock cannot establish live response latency.
