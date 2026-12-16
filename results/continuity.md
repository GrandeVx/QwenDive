# Seeing short events and answering earlier

[Native runtime](../native/README.md) · [Measured outputs](continuity.json) · [Earlier baseline](runtime.md)

## Repeated captions on the same screen

The original adaptive worker could start an answer during speech and start another one without a new voice onset. The revised [adaptive policy](../native/README.md#continuous-observation-profiles) keeps processing media, waits for a pause and limits generation to one response window per detected speech segment. It also checks for repeated output. The earlier benchmarks below describe the original worker.

We ran the [dialogue probe](../lab/native_dialogue.py) with synthetic speech. These are individual cases on the GB10.

- **Static hotel search, Italian.** With “Hotels in Rome” in the search box, we asked what the user had searched for, what was on screen and the first hotel's name. The original worker answered “The search bar is at the top center” twice and began repeating the phrase again during silence. The revised worker still got both opening questions wrong. It detected the duplicate despite a missing first turn terminator, reset dialogue history on the next onset and answered “Hotel Luna” correctly. The original also named the hotel during a longer, unfinished response. Suppressing unchanged images between releases in a separate experiment still gave “The search bar” twice.
- **Changing counter, English.** On a fictional video page, the same subscriber question twice produced “742” twice. The installed worker reported one duplicate and one recovery. It then answered “12 videos.” and “Ocean Studio.” Both identical replies were appropriate. This demonstrates the cost of the heuristic. A legitimate repeat can clear useful context.
- **Repetition within one answer.** With a changing counter on the hotel page, a candidate repeatedly emitted “Search for hotels in Rome” and exhausted the input queue. After adding rollback the repeated chunk was withheld. The next two questions received a description of a travel app and the first hotel's name. A stalled response remains incomplete.

The recovery mechanism provides no guarantee of understanding the next question. It does not classify speech, block phrases or change the weights.

## A name that disappears before the decision

The Mac showed an empty fictional customer list. At 1.2 s a single name appeared. At 1.4 s it disappeared. The question began after the list was empty again. Each trial reset the session. The three names were absent from the spoken question and instructions.

| Profile | Brief image in history | Exact name and one completed turn |
|---|---:|---:|
| Live HD | 0/3 | 0/3 |
| Continuous with adaptive pauses | 3/3 | 3/3 |

Live HD produced “John Smith” on all three trials. The adaptive profile returned Maya Reed, Oliver Clark and Julia Park. The measured intervals between the two send calls ranged from 197 to 201 ms. This test begins with a supplied PNG. A real screen change can still occur between two captures.

## Same moving screen and speech

The [replay](../lab/native_live.py) delivered 80 distinct screenshots and 800 packets of synthetic English speech and silence in 16 s. We required an exact name and one completed turn per question. Times start at the last voiced 20 ms packet and end on the Mac. They include SSH and client scheduling. They exclude capture and rendering.

| Profile | Distinct images in history | First committed text, question 1 / 2 | Outcome |
|---|---:|---:|---|
| Live HD | 32 | 2,685 / 2,424 ms | Both correct |
| Continuous vision, 500 ms | 80 | 2,785 / 2,485 ms | Both correct |
| Model choice, 500 ms | 80 | — / — | Silent |
| Model choice, 200 ms | 80 | −779 / 2,004 ms | Started before the question ended, repeated the first name |
| Adaptive, installed run A | 80 | 1,044 / 944 ms | Both correct |
| Adaptive, installed run B | 80 | 945 / 945 ms | Both correct |

The two installed adaptive runs produced an initial provisional text fragment after 644 / 524 ms and 644 / 543 ms. This can be a single letter. The Mac app controller separately received “L”, “Lily”, “Lily Adams” and the corresponding three fragments for Nora Scott. A provisional caption cannot move the pointer, change a note or complete a turn. In an earlier test, a partial response arrived during speech and was revoked. The installed version suppresses previews on active-voice blocks and the Mac discards superseded revisions.

The overall update delay still has a long tail. For the adaptive runs the 95th percentiles were 645 and 646 ms, compared with 604 ms for Live HD. The 200 ms mode reached 1,837 ms at p95. Shortening every unit can create more GPU work than the worker can drain at realtime speed.

## Interpretation

- **Vision.** The new modes insert up to three changed overviews, in arrival order, before the audio embeddings of a unit. The 100 ms acoustic encoder keeps advancing. The language model consumes those changes together at a boundary. Static screens reuse cached features. Each view is 64 visual tokens at a fixed 602 × 336 input grid. Live HD retains its extra detail pass. The new modes trade that detail for more temporal coverage.
- **Autonomy.** The two model-choice modes evaluate the model at each current boundary, including silence and active speech. There is no speak bonus and the worker honors a listen token mid-answer. A newer voice revision can still cancel older work. The adaptive mode additionally reuses the +5 speak-logit adjustment once at voice release, instead of waiting for a fourth decision. There is no transcript or phrase matcher. This adjustment is a runtime prior and can cause premature replies.
- **Timing.** The adaptive profile keeps regular 500 ms boundaries and adds an early boundary after at least ten energetic packets and eight quiet packets. Release is sampled at 100 ms intervals. It streams provisional fragments while generating the rest of the block. The test changes visual density, scheduling and token selection together. These measurements do not isolate the effect of any single change.
- **Scope.** The tests concern observation and conversational answers. They provide no evidence that the underlying model improved at clicking or typing. The new profiles are only available for the observation-only desktop. Studio keeps the earlier action pipeline.

## Interruptions and sustained input

The interruption replay injected sustained PCM energy at 7.30 s during the first adaptive response. The worker revoked that decode and a fresh Studio session closed its first silent unit at 183 tokens without text.

In one 75 s run with a changed source image once a second, all 750 acknowledgements arrived and all 163 closed units used the correct final frame. This included three KV window compressions. Median acknowledgement delay was 87 ms and p95 was 463 ms. The model ended nine turns, stalled twice and repeated a refusal to pin a note three times. The desktop observer cannot write notes into the page. A sustained stream does not guarantee conversational accuracy.

All runs used the same converted Venus weights on one GB10. The JSON uses the run labels recorded during development. The adaptive rows numbered 3 and 4 are the installed validation runs. Other policies and the brief-image task were tested in the isolated candidate before the preview and status display fixes. The sample is small, with repeated prompts, one synthesized voice and fictional screens.
