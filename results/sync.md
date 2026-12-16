# Synchronizing generation with ongoing perception

December 16, 2026 · DGX Spark GB10 · [Measured values and output strings](sync.json) · [Previous speech encoder study](revision.md) · [Setup](../native/README.md#synchronized-mac-control)

**The same PCM and image produced the same text at all 74 decision boundaries across three delivery schedules with synchronization enabled.** The previous worker changed its text in three blocks when given one hop in advance. Both workers still answered three of six questions correctly during normal playback. One run per condition cannot establish general determinism or an accuracy gain.

## Why timing mattered

Originally, a later speech onset already buffered at prefill time forced LISTEN inside the media prefill. An onset during generation instead rewound the generated suffix and appended LISTEN separately. If the onset reached the worker after the last revision check, the response could enter history even while the GPU was still finishing the unit. This changed cancellation timing and the grouping of prefill operations.

The synchronized worker keeps a single media prefill shape. While generation is in progress, the audio and visual encoders remain active. After GPU completion, the writer checks the input sequence and speech revision under the input mutex. It can publish a result only when at least five more 20 ms samples have arrived. They are used for freshness checks and stay in the next unit for inference. No new audio tokens are inserted into the current decision.

A new acoustic onset cancels pending output. A newer image cancels a pending POINT, CLICK or WRITE proposal. Ordinary captions are allowed to describe the preceding frame. If the stream fails to advance for 350 ms after GPU completion, the worker discards the result. On cancellation it restores the prior language cache position and repetition history, keeps the media, and closes the unit with LISTEN. No generated text or turn end is sent. The Mac still checks freshness and requires approval before acting. A change after the commit can affect the next decision.

## Scheduling experiment

Each worker saw the same synthetic hotel and channel screens and the same 37 seconds of English speech and silence. Every scene started a fresh session. The last decision had a further 100 ms of silence for the freshness check. Audio arrived over SSH from the Mac. No microphone, screen capture or action executor ran.

| Delivery | Worker | Canceled | Forced before generation | Changed text | Changed result | Closing delay p50 / p95 |
|---|---|---:|---:|---:|---:|---:|
| Paced | Previous | 6 | 0 | – | – | 164 / 802 ms |
| Paced | Synchronized | 6 | 0 | – | – | 164 / 804 ms |
| Delayed | Previous | 1 | 0 | 0 | 0 | 165 / 802 ms |
| Delayed | Synchronized | 6 | 0 | 0 | 0 | 167 / 808 ms |
| One hop ahead | Previous | 0 | 6 | 3 | 20 | – |
| One hop ahead | Synchronized | 6 | 0 | 0 | 0 | – |

- Paced playback sends a packet every 20 ms. Delayed playback holds the first 13 packets after each fixture's leading silence and releases them together at 260 ms, without editing PCM. The third schedule submits through one 100 ms hop past the boundary before reading the decision. It has no playback clock.
- Counts compare each worker against its own paced run. Changed result counts a change in text, turn end, listen status or context length. A length difference can persist across later blocks. These are neither independent errors nor proof of identical KV values. Canceled and forced counts are separate.
- Closing delay runs from the nominal end of the unit to receiving its result on the Mac. It includes network, queueing and decoding. It does not measure time from finishing a question to a useful answer. The synchronization check itself took a median of 0.001 ms after GPU completion during paced playback. With delayed packets its p95 was 126.7 ms.
- The synchronized worker returned 742, Ocean Studio and 12 on the channel. It still proposed writing the visible search term instead of reading it, and proposed clicks for the remaining hotel questions. Both workers produced unsolicited output before speech.

## Interruption checks

A separate synthetic control produced POINT|300|200. Three fresh sessions then repeated that input and challenged the pending output. A loud PCM block interrupted generation after three speculative tokens. Replacing the screen discarded twelve tokens. Withholding the next audio hop discarded twelve after a 350.5 ms wait. All three returned empty text, no turn end, and 195 context tokens (121 prompt + 72 media + 2 closing tokens). The uninterrupted control retained 206.

These checks cover this particular proposal and schedule. A changing screen can invalidate legitimate actions. Speech detection uses energy and does not determine whether an utterance is an instruction. Arrivals beyond the 100 ms horizon can still change output during long generations. Clients that wait for every single block before sending the next one will starve this profile.

## Reproduce

After [installing the synchronized worker](../native/README.md#synchronized-mac-control), run from the project root on a Mac with the same system voice and fonts.

```sh
source realtime/host.sh
mkdir -p results/web
out=$(mktemp -d results/web/sync.XXXXXXXX)
.venv/bin/python -m native.diagnostics.fixtures "$out/media"
.venv/bin/python -m native.diagnostics.sync "$out"
.venv/bin/python -m native.diagnostics.sync "$out" --sync
.venv/bin/python -m native.diagnostics.sync "$out" --sync --checks
.venv/bin/python -m native.diagnostics.sync "$out" --report
```

## Conversation and control

An initial follow-up on the same GB10 separated the stock Venus conversation prompt from the Mac action prompt. Both profiles in this comparison used five speech updates and a 500 ms decision boundary. The [later 1 s profile](#long-conversations) is now the default. In conversation mode the decoder chooses LISTEN before the first acoustic onset, using the same prefill and cache grouping as a normal LISTEN. This prevents a generated suggestion from entering the initial history. The restriction ends at the first onset. Noise may trigger it. There is no speech transcription, automatic reset, forced answer or fallback model.

The synchronized Mac panel clears its previous caption on each new acoustic onset. After 30 acknowledged quiet hops without visible output it reports no response. A stalled fragment remains visible with an interruption label. Later text can still arrive. This is feedback about the stream. It cannot determine whether the user asked a question.

### What the replays showed

One run per condition with synthetic English audio. No microphone, real screen capture or input events. The two profiles differ in both instructions and startup behavior. These are exploratory observations.

- **Static channel.** The installed conversation worker returned 742 and 12. It garbled and repeated the channel name, including the correct words “Ocean Studio”. The Mac controller received all 191 acknowledgments including the final synchronization hop. There was no text before the first onset. The corresponding control smoke test generated 21 characters before speech. The client withheld them from the screen, but they remained in the control worker's history.
- **Static hotels.** The conversation worker skipped the first question, then said the search field was empty despite the visible words “Hotels in Rome”. It named Hotel Luna and repeated it.
- **Changing screens.** A synthetic counter advanced every 400 ms in the same two scenes. With one audio hop ahead, Venus read “Hotels in Rome” and described the booking interface. It left the channel name unfinished and missed the first hotel. A moving counter can change the answers.
- **New customer list.** A separate paced replay used the four questions from [realtime_check.py](../lab/realtime_check.py). In conversation mode the first answer stopped at “The first customer's”. Venus returned Olivia Green when asked for the last customer, then correctly read Sarah White and Oliver Clark after the list changed. Control mode suggested a click before speech, identified the first two names and gave no text after the change.

The two profiles failed on different questions. These runs do not establish an overall accuracy improvement. To repeat the static conversation run with the same media directory as above after installing both profiles, use `.venv/bin/python -m native.diagnostics.sync "$out" --dialogue --modes paced`. The output files use a separate `-dialogue-` suffix.

## Long conversations

**A live failure on macOS.** In an 82.9 s read-only session at 500 ms, the Mac received 829 consecutive audio acknowledgments. The worker returned three text fragments in one incomplete turn, the last at 17 s. It emitted no text for the remaining 65.9 s. The first silence preceded language cache eviction. There was no transport timeout. The log contains no audio, screenshots or answer text. Acoustic events cannot tell us how many questions were asked or understood.

We then varied the decision interval and retained images together. The 1 s path revises ten speech tokens and takes the last image. The 500 ms path revises five and takes up to three images. Both accept 20 ms PCM packets. The Mac still sends changing screens during generation.

| Reused development input | 500 ms | 1 s |
|---|---:|---:|
| Original synthetic speech | 6/9 | 8/9 |
| Amplitude divided by seven | 7/9 | 9/9 |
| Reduced amplitude plus seeded noise | 7/9 | 9/9 |

Each cell counts **question windows with at least one turn end**, regardless of correctness. A repeated answer can close several times in one window and counts once. One run per cell, one synthetic English voice, nine questions in the same order. A counter changes every 400 ms. The scenes show a channel, hotels and two customer lists. The replay sends one extra audio hop before waiting. It has no playback clock. The longer setting also avoided cache eviction on these inputs. It can miss visual changes and delay replies.

The 1 s profile still skipped a hotel question at original volume. In a separate paced replay with shorter gaps, it described the booking page into the next question and missed the hotel name. Preventing LISTEN during an unfinished reply was also tested separately. It caused an unsolicited instruction about counting videos after the correct subscriber count and was left out.

To rerun with the media directory created above, use `.venv/bin/python -m native.diagnostics.long_dialogue "$out" --ms 1000 --level noise`. Available levels are `original`, `quiet` and `noise`. Repeat with `--ms 500`. For the shorter, paced comparison use `.venv/bin/python -m native.diagnostics.sync "$out" --dialogue --second --modes paced`.

## Reading versus acting on Spark Flow

We used [an existing application screenshot](../fixtures/spark-flow/screenshot-flow.png) with a 1280 × 800 input. This image was already used in earlier Qwen experiments. The new English sequence used Samantha at 160 words per minute, one second of initial silence, ten seconds per request, and the same image throughout. The two profiles started separate sessions. No executor was attached. A second run reproduced the same text fragments and turn endings at the same media boundaries.

| Request | Synchronized control, 500 ms |
|---|---|
| What does the button with the check mark under the video say? | Suggested writing unrelated text from the screen. |
| Point to that button. | Repeated the request and suggested clicking Approve in prose. |
| Click it. | Returned “Click it.” |
| Click the Approve button. | Returned “Click the 'Approved' button.” |

The 1 s read-only profile received just the first question and correctly returned “Approve”. The control profile emitted **no complete POINT or CLICK** in the three action requests. This failure occurs before coordinate accuracy or execution can be measured. The sessions differ in both prompt and timing. Neither isolates a defect in the weights.

Run `source realtime/host.sh` and `.venv/bin/python -m native.diagnostics.grounding` on a provisioned Mac to print the timed fragments, turn-end flags and cancellations. The [runner](../native/diagnostics/grounding.py) has no executor.
