# Voice interruptions and visual work lists

The [hotel](../mac/continuous-hotel.command) and [invoice](../mac/continuous-focus.command) launchers operate isolated, fictional WebKit pages. The [instructions](../mac/README.md#continuous-spark-session) cover the voice controls. A three-minute session ends even if a job is still running.

## What changed

The old client stopped at ten decisions per utterance. This could interrupt a batch while the microphone was still listening. Dialogue mode allows 48 decisions per goal, shows the remaining time and distinguishes a model verdict from a repeated click, cancellation, uncertain coordinates, step limit or timeout.

Parakeet runs on the Mac. Speech activity revokes pending clicks. After a final transcript Qwen chooses an operation. KEEP preserves the current goal, its progress and the queue. ADD appends new goals. DO replaces the list. STOP cancels it. ASK displays a question and holds the original request for a spoken clarification. RESUME restores suspended work after a blockage and starts with a fresh visual decision.

NOTE, MOVE and ERASE use the same decision. Qwen reads the current screenshot and returns text and display coordinates or an existing note ID. The Mac draws nonactivating panels outside WebKit. It sends the note list back to Qwen with the next speech request. The model never receives a screenshot of the rest of the display. A blocked retry uses the saved goal and speech before looking at the current screen again. The action request always uses the current screen.

The Mac sends the full viewport scaled to a 1000 × 1000 square in dialogue mode. This trades the original aspect ratio for matching pixel and normalized coordinates. Before a final click, the same Qwen model independently locates the proposed label without seeing the original point or history. If the two predictions differ by more than 25 units on either axis, a third localization can resolve the disagreement. An abstention or three incompatible points blocks the click. This costs up to two extra model calls per click. Agreement can still be wrong, especially on repeated labels. The client rechecks speech and screen pixels after the cursor moves. No DOM labels, element bounds or fixture state enter inference.

## Reproduction

Run on the Mac with the existing Spark connection. Choose a new directory each time.

```sh
.venv/bin/python -m lab.dialogue_check --cases voice queue stop batch --output results/web/dialogue-trial
.venv/bin/python -m lab.dialogue_check --cases clarify resume --output results/web/recovery-trial
.venv/bin/python -m lab.dialogue_check --cases notes voice-notes --output results/web/notes-trial
```

The [recorded run](dialogue.json) checks the reloaded app state independently of the model's completion signal. Voice and voice-notes use the macOS Alice voice via WAV, local Parakeet, and Qwen4-35B-A3B on the Spark. The remaining cases inject final transcripts, bypassing recognition. No microphone is needed.

- Notes checks reading the third visible name, movement, a second note, selective deletion, unchanged pixels and identical app state. Voice-notes checks the name, bottom-left placement and removal with zero clicks.

- Voice and queue require completion of exactly the three urgent service requests, resumption after a comment, then a queued switch to rooms awaiting cleaning. Queue injects the interruptions immediately after clicks three and four.
- Stop injects “Fermati subito!” after the first click and allows no further clicks or record changes.
- Batch requires the eight outstanding January invoices to be paid, including overdue ones. All other records must be unchanged. The month filter must remain selected.
- Clarify checks navigation, an ambiguous number, “Continua” without an answer, and a subsequent explicit identification of two rooms. There must be no click between the ambiguous request and the answer.
- Resume reconstructs a lost selection and injects a blocked goal for two specific rooms. A comment must leave it paused. An explicit retry must persist exactly the two requested changes. The setup clicks are only in the evaluator.

The original four checks passed once in the recorded sequence before ASK and RESUME were added. The voice replay took 28.1 seconds including the spoken clips and gaps. It paused twice and sent all eight clicks after finalized speech. The invoice case took 73.8 seconds and 28 clicks across two goals. A 60-second deadline would have cut it short. Timings include model calls and local dispatch, and may benefit from cached images.

During recovery testing the model initially ignored a short navigation request and combined a queued step with ongoing work. After adjusting the routing prompts and adding a text-only navigation check for idle KEEP decisions, the affected replays passed separately. The clarification case waited for explicit IDs and changed only rooms 103 and 203. In the blocked case a comment left the goal paused and “Continua” led to both edits. The synthetic voice replay produced DO, DO, KEEP and ADD. These results come from separate runs, not a single uninterrupted session.

Earlier iterations cleared the month filter, changed records outside January, or interpreted a reference to tasks as a reference to rooms after a missed click. One concurrent audio test stopped when the second utterance arrived before the filter was set. These are small regression checks on synthetic data. They do not establish reliability on real accounts, background speech or arbitrary apps. A cancellation cannot undo an edit already dispatched.

## Overlay check

The Italian WAV replay on Hotel Riva 19 wrote “Andrea Galli”, moved the panel to the bottom left and erased it without dispatching a click. The first note was acknowledged by the Mac 319 ms after final transcription in one warm run. That interval excludes speech detection, transcription and display refresh. In the two-note check the other note survived a targeted removal. Separate panel checks confirmed identical WebKit pixels before and after placement. Questions can still be awkwardly worded and a placement request can be mistaken for a reference to a region of the screenshot.
