# Studio · a correct answer and four failed actions

16 December 2026 · Mac WebKit, GB10, BF16 Realtime-Venus-Omni · [Outputs](studio.json) · [Earlier pilot](studio-pilot.json) · [Runner](../lab/studio_check.py)

**One of five requests met its exact goal.** The model finished all five turns. A completed turn, a well-formed action, a successful UI operation and a correct outcome are four different signals.

| English request, abbreviated | Venus output | What happened |
|---|---|---|
| Give the subscriber count | `742` | Correct number |
| Point to New task | `POINT\|100\|0` | Pointer appeared at the top edge, outside the field |
| Write Call Alex in New task | `WRITE\|100\|320\|Call Alex` | Correct payload, wrong position. Draft unchanged |
| Click the first task | `CLICK\|107\|23` | No control there. Checklist unchanged |
| Pin Call Maya | `NOTE\|Call my colleague.` | The note was pinned with the wrong text |

The client executed all five command types using known coordinates in a separate deterministic WebKit check. This validates the action surface. The five questions above probe the model. The point was scored by inspecting its position. The edit and click were rejected by page hit testing. The note was judged against the requested literal wording.

## Protocol

Each request opened a fresh copy of the fictional [Harbor Journal](../fixtures/studio/index.html) at 960 × 550 and started a new model session. macOS Samantha synthesized English at 160 words per minute. Audio included 0.5 seconds of leading silence, six seconds of trailing silence and padding to a whole second. The replay drove the actual client callback with 20 ms samples at wall-clock speed. The screenshot stayed fixed during each turn. The runner applied the first complete action after replay if the page was unchanged. This test excludes human microphone conditions, changing-screen races, desktop capture and long conversations.

The [pilot](studio-pilot.json) reused a single window across fresh model sessions. Its initial note already said “Call Maya before publishing.” Venus returned that visible phrase verbatim. The repeat used an unrelated initial note and fresh windows. Both runs read 742, pointed to the top edge and missed the field and the checklist. The change in note text is consistent with copying in the pilot. Two observations cannot determine the cause.

## Live controller smoke test

A separate run fed the same note request through the Studio event loop with synthetic PCM in place of the microphone callback. The WebKit window supplied fresh snapshots throughout the turn. The controller applied `NOTE|Call my aunt.` and the page state contained “Call my aunt.” This verifies delivery to the real page while exposing another incorrect paraphrase. This smoke check is outside the five independent requests.

## Reproduce

After [setup](../docs/setup.md), run on the Mac with the Samantha voice installed. These commands do not open the microphone or capture the desktop. The replay opens several test windows. Save to a fresh path.

```sh
./demo.command check
source realtime/host.sh
.venv/bin/python -u -m lab.studio_check > studio-replay.jsonl
```

The runner writes one JSON object per question. The checked-in records are formatted as a JSON array. It reports observations for manual scoring. Process success alone says nothing about task accuracy. The layout, voice, task order and checkpoint are fixed. Five requests cannot estimate a general success rate.
