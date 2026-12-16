# Conversational memory on the Spark

## What failed

In the 200 ms correction replay, Parakeet returned one complete sentence, “Mostrami le fatture da pagare per marzo, anzi no, quelle pagate.” The client kept that sentence in history but sent only new utterances with the latest screen. After selecting Pagata, Qwen reported F with the month unset. The condition survived transcription and was lost in the action sequence.

I replayed that final sentence without audio, once per variation, from fresh copies of the same ledger. Repeating the raw sentence on every screenshot still failed, including with a reminder to check each requirement. Replacing it by hand with “Mostrami le fatture pagate per marzo” worked. This diagnostic motivated an explicit current goal. It does not isolate a particular internal failure in the model.

## How it works

1. The Mac preserves every finalized utterance. Partials can be revised or discarded. The normal launcher for this experiment allows only pointer previews until finalization.
2. With `--focus`, the [Spark worker](../lab/spark_session.py) gives Qwen the previous finalized utterances and the latest one. This text-only call produces a single Italian command or STOP. It sees no screenshots, application metadata, expected answers or example controls. The model decides what changes, what survives, and when to reset.
3. Qwen receives the corrected goal with the latest screenshot at every step. The worker keeps the goal even after acknowledging a click and dropping an older image. New finalized speech changes the cache key. The controller discards superseded decisions and checks screen freshness before clicking. STOP returns B without starting a visual action. A malformed or truncated goal stops the run.
4. The goal expires with the SSH session. Microphone event files omit text, replies and goals. Synthetic replays retain them for diagnosis. No training, new model, desktop capture or server change is required.

The visual model can still misread a control, miss a click or claim completion prematurely. F remains the model's judgment. The tests independently check application state. The resolver can also misinterpret ambiguous references because it sees speech history without screenshots. Long sessions may exceed the context window. Earlier actions cannot be undone by a later correction.

## Fixed final transcripts

The [runner](../lab/memory_check.py) compared both modes on seven dialogues with three retained images, early clicks disabled and fresh WebKit sessions. It used the existing Qwen4-35B-A3B service on the Spark with thinking off. Identical finalized text bypassed the recognizer. Test expectations and page state stayed outside inference. The evaluator checked application data after reload and the model's stop code. In multi-turn cases it checked the final data and the sequence of stop codes, without asserting every intermediate view.

The [final run](focus.json) passed 7/7 with focus and 6/7 without. Only the merged correction failed without focus. The other cases corrected the month, switched between similar customer names, narrowed a completed view, reset criteria, cancelled a request and corrected the recipient of an edit in a second fictional app. Two cases rearranged the controls. Both modes changed only Mario Rossi in the account test. Neither mode made any other writes.

These are development cases. An earlier focus version resolved the customer correctly but opened a record, cancelled and then tried to type via a click-only interface. The revised prompt states the available input method and asks Qwen to use selection controls for narrowing a collection. It also distinguishes a previous reset from a new instruction. No application names, control labels or coordinates appear in the policy. More varied apps and independent trials are needed before drawing an accuracy estimate.

## Synthetic voice

The [audio runs](focus.json) used the same two Italian Alice clips, local Hex Parakeet v3, 480 ms previews, seed 73 and three retained images. Qwen reconstructed “Mostrami le fatture pagate per marzo” in all six final turns. Each run ended with F, the two filters selected, four matching rows after reload, no open editor or menu and no writes. The last stop is measured from the final transcript of the correction, excluding recognition and earlier actions.

| Inserted silence | Preview only, final to stop | Early enabled, final to stop |
| ---: | ---: | ---: |
| 200 ms | 4,778 ms | 4,143 ms |
| 2,400 ms | 3,193 ms | 3,253 ms |
| 6,500 ms | 5,261 ms | 3,366 ms |

At 200 ms the two clips became one final sentence. The preview-only run clicked 751 ms after finalization. With early execution a menu opened before finalization. At 2,400 ms new speech interrupted both attempts. At 6,500 ms the preview-only agent returned B on the first instruction despite a correct goal and recovered when the user corrected it. The early run completed both turns. The final state score does not imply every intermediate request succeeded.

The ten completed goal calls took a median 233.5 ms on the Spark (209–325 ms). This is only the text resolution step. We ran each combination once on a shared service. These timings do not predict live microphone performance.

## Reproduce

Use the existing Mac environment, Hex Parakeet v3, the stock Spark service and fresh output directories. These commands exercise only the local test apps.

```sh
.venv/bin/python -m lab.memory_check --output results/web/dialogue
.venv/bin/python -m lab.continuous_check --focus --images 3 --output results/web/focus
.venv/bin/python -m lab.continuous_check --focus --images 3 --early --output results/web/focus-early
```

The first command compares the original and focused clients on identical finalized text. It alternates order and checks the final state after reload. The other commands use synthesized Italian audio at real-time speed. Pass `--clips-from` with an earlier clip directory to reuse the same recordings. The extra inference adds latency after finalization. The worker reuses the result on subsequent clicks, but the controller bypasses exact preview reuse in focus mode to give corrections and STOP a chance to take effect.
