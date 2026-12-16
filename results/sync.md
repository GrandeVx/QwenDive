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
