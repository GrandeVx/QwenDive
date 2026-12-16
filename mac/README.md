# Mac client

[First installation](../docs/setup.md) · [Live Studio and Desktop](../README.md) · [Benchmark index](../results/README.md)

For the current native runtime, use [native-sync.command](native-sync.command) after [provisioning](../docs/setup.md#native-mac-session). [desktop.swift](desktop.swift) owns the panel, screen capture, pointer and confirmation of real actions. [desktop.py](../desktop.py) owns audio capture and transport.

## Earlier Qwen window demo

The remaining sections describe earlier experiments with separate dependencies. Run from the repository root.

```sh
swift mac/qwendive.swift --self-test
swift mac/qwendive.swift --replay fixtures/spark-flow/screenshot-flow.png --label Approve --seconds 2
swift mac/qwendive.swift --list
swift mac/qwendive.swift --window 12345 --label Continua --seconds 30
```

Both modes cap the longest edge at 720 pixels for inference, preserving aspect ratio without upscaling. Use `--max-edge N` with a positive integer to override the cap, for example `--max-edge 1440`.

Replay displays the original PNG scaled to fit without stretching. It uses CoreGraphics to downsample the file directly when needed and sends it once for inference. It never lists or captures windows and needs no Screen Recording permission. The image stays visible for eight seconds after the reply by default. Use `--seconds` to change that duration. A bad image, failed request or invalid reply exits with a nonzero status.

For live mode, replace `12345` with the ID of one on-screen window from the list. Check the app and title before selecting it. The list prints window metadata locally. Listing and live mode may request Screen Recording permission for your terminal. The self-test runs before AppKit starts and uses no capture or network.

The default label is `Continua`. Quote labels with spaces. In live mode, omit `--seconds` to run until **Ctrl-C**. Closing, minimizing or losing the window, or a capture failure, stops the demo. Run `--list` again to choose a new window.

Live capture waits 200 ms after each sample by default. Use `--interval-ms N` (20–2000) with `--window` or the live check. Delays of a second or more can hide the dot between samples under the freshness rule.

To try more frequent captures with smaller images, run `python3 mac/live_check.py --interval-ms 50 --max-edge 640`. This trades more capture work and less image detail for a chance at faster replies. Compare event-to-result, frame-to-result and inference times with the defaults (`python3 mac/live_check.py`).

## Continuous Spark session

Launch [Hotel Riva 19](continuous-hotel.command) or [the fictional ledger](continuous-focus.command). Both run `--dialogue` for 180 seconds. Wait for “Microfono attivo”. Ctrl-C ends the session. The window shows remaining time, current goal, step number and queue length. The purple cursor previews a target and flashes orange on click. Both the cursor and status strip stay out of the model input. The window ignores physical mouse input.

Try “Mostrami le attività urgenti” and wait for the filtered list. Say “Segnale tutte come completate”. While Qwen is working, try a comment such as “Che bella questa schermata”, then “Poi mostrami le camere da pulire”. Say “Fermati” to cancel. The hotel includes arrivals, rooms, service tasks, a change log and undo. Only fictional records are available. Each launch starts fresh.

On the initial reservations page try “Segnati il nome della terza persona”, then “Sposta la nota in basso a sinistra” and “Cancella il nome da lì sopra”. Wait for each result. Up to four yellow notes can float anywhere on the display hosting the demo. You can refer to a note by its number. Notes last until erased or the session ends. They are visible over other windows, ignore mouse input and stay out of the screenshots. Only the demo viewport is captured. Qwen receives the visible notes as text with IDs and positions, so it can resolve later references. A note request during a task pauses work until “Continua”.

Speech activity suspends clicks immediately upon detection. After transcription, Qwen decides how to update the work list. Noise without recognized speech can leave work paused. A correction replaces the whole list. Already dispatched edits remain. Each goal has a budget of 48 decisions including waits and the final verdict. Override it with `--steps N` (1–64). Only a completion verdict advances the queue.

- If Qwen shows a purple question, answer it aloud. For example, specify both room numbers when the spoken reference is ambiguous. A comment or a request to continue leaves the question open.
- If Qwen reports a blockage, a repeat or the step limit, say “Continua” to try again from the current screen. The goal and queue stay suspended through comments. A retry renews the decision budget and retains the duplicate-click guard.
- “Fermati” cancels the work list. Ctrl-C ends the session and saves the event trace. Qwen can misinterpret speech or declare success prematurely. Check the records.

The previous single-goal mode is still available via `continuous.py --mic --focus`.

Focus uses the same Qwen model for one extra text request per new final transcript. Spoken corrections and cancellations can change the active goal. The worker keeps it through clicks and screen changes, in memory for the current SSH session. A provisional prediction cannot replace the final decision. Only the separate `--early` option allows a click before finalization. WAV replays record resolved goals. Mic traces omit them. [Results and limits](../results/focus.md).

The [60-second launcher](continuous-live.command) starts the mic only on explicit launch. Wait for “Microfono attivo”. This older mode shows a pointer for previews only. A completed utterance can trigger automatic clicks in the local fictional ledger. Ctrl-C ends the trial. Only synthetic data should be used. The model can accidentally edit fictional records, including when asked only to display a view.

Use the local Python environment with Pillow and sounddevice and the Hex model described below. SSH must work non-interactively to the configured Spark. Override the destination with `QWENDIVE_SPARK=user@host` if needed. The Python worker runs over SSH stdin/stdout with no installation or new listener. It uses the existing HyperFlare loopback port 8894 directly. Audio stays with the local recognizer. Transcript updates and changed viewport PNGs go to the Spark. The Mac saves timed events and the final fictional state in a new directory under `results/web/`. Microphone traces omit transcript and model reply strings. Terminal output includes them.

```sh
.venv/bin/python -m lab.continuous_check --output results/web/comparison
.venv/bin/python -m lab.continuous --wav results/web/comparison/correction-2400.wav --images 3
.venv/bin/python -m lab.continuous --mic --seconds 60
```

The first two commands use synthesized speech. The comparison returns nonzero if any case fails. Choose a new output directory each time. Use `--images 1` for current pixels only, or 2 through 8 for a rolling window including the current image. Text history stays in the session. By default provisional clicks are only displayed. An immediately adjacent, byte-identical final transcript can reuse the proposal after a fresh pixel and viewport check.

At speech onset the default client sends the screenshot and the stable beginning of the text to HyperFlare. The single continuation token is discarded. While preparation runs, only the newest pending speech request is retained. Changed pixels invalidate the preparation. A failed preparation leaves normal inference available. Use `--no-prefill` for the baseline. The [engine comparison](../results/engine-prefill.md) also uses `--isolated` and `--native` on port 18894. Those flags require a separately started test service and are never selected by the launchers.

The [experimental launcher](continuous-early.command) uses `--early --images 6 --preview-ms 960`. The optional `--early` flag permits one automatic click per utterance on provisional transcripts in the isolated fixture. It requires the same target label on successive revisions with unchanged pixels and coordinates within 10 units per axis on a 0–1000 scale. Agreement does not guarantee correctness. A click can happen before a correction and cannot be undone. The standard launcher keeps this disabled. Every follow-up click needs a fresh Qwen decision. After completion a changed screen can trigger observation only. The session ends with the SSH process.

To experiment with how often Hex transcribes partial speech, try the same synthetic clip at 480, 800 and 960 ms. The activity detector still processes every 40 ms block.

```sh
say -v Alice -r 150 -o results/web/long.wav --file-format=WAVE --data-format=LEI16@16000 \
  'Mostrami tutte le fatture di marzo e poi, tra queste, vorrei vedere soltanto quelle che sono già state pagate.'
.venv/bin/python -m lab.continuous --early --images 6 --preview-ms 800 --wav results/web/long.wav
```

## Parakeet v3 with Hex

The [Parakeet launcher](parakeet-live.command) uses the current project environment, a running Spark tunnel at 127.0.0.1:18895 and an installed Parakeet v3 model in Hex on the Mac. It was tested with the Hex 3.8.1 CLI. Check `hex model list --json` for `parakeet_v3`. The client explicitly selects the model and Italian for each file without changing Hex settings.

The microphone starts only with the launcher or `--mic`. Wait for “Microfono attivo”. Say “Mostrami le fatture da pagare per marzo”, then “Anzi no, quelle pagate”. Clicks after a pause are automatic, confined to the fictional ledger. Use Ctrl-C to stop. Use fictional data only. Speech, actions and goals appear in the terminal. The test stores screenshots and action traces under `results/web/`. Microphone transcript fields are omitted from the saved event log. Hex receives a temporary local WAV per hypothesis, removed when the command exits. Only text, action history and demo screenshots go to the Spark.

The installed model exposes file transcription. Audio is read in 40 ms blocks. Two blocks above the energy threshold mark activity. New speech interrupts older plans. A separate worker transcribes cumulative audio approximately every 480 ms, keeping the newest unsent partial and all completed turns. Thirteen quiet blocks (520 ms) end an utterance. Noise, long pauses and very soft speech can still affect segmentation. A continuous utterance longer than 30 seconds stops the trial.

Qwen gets the session's completed utterances, requested views, click descriptions and outcomes when resolving the next goal. Each action uses the current goal, fresh screen and recent visual action history. After a read-only turn or while a transcript is provisional, the Mac checks for changed pixels every 200 ms when the visual loop is free. A changed frame can trigger a read-only preview. Only final speech can initiate clicks. In-flight model calls run to completion. The client discards obsolete actions. Already delivered clicks cannot be retracted.

When Qwen proposes completion or reports being blocked on a view, it checks each requested selection separately on that screenshot. Missing evidence ends the turn with B. If the selections pass, Qwen checks the full goal. A positive verdict reports F. The trace preserves the original decision. This adds model calls and can miss valid views without explicit selections. These visual checks do not enforce read-only access. The client can edit fictional records.

From the project root, install Pillow and sounddevice in the project's Python environment. The comparison scripts additionally need the Vosk setup below. The first three commands use synthetic Italian speech and leave the microphone off.

```sh
.venv/bin/python -m lab.live_voice --stt parakeet --demo
.venv/bin/python -m lab.stt_check --output results/web/stt-run.json
.venv/bin/python -m lab.voice_check --output results/web/voice-run
.venv/bin/python -m lab.live_voice --stt parakeet --mic --seconds 60
```

Use fresh output paths. The two comparisons also accept `--clips-from` pointing to an earlier synthetic Omni suite. `--conversation` enables the session history and screen-change checks for Vosk as well. Use `--no-conversation` to run the older view-only memory baseline.

## Local streaming speech

Use [voce-live.command](voce-live.command) for the 60-second microphone test on the isolated invoice ledger. Wait for “Microfono attivo”. If prompted, allow microphone access for the terminal. Say “Mostrami solo le fatture scadute”, pause, then ask for another filter. Ctrl-C stops listening. Only use fictional goals. A pause can finalize an utterance before you intended. There is no confirmation dialog or undo for clicks already delivered. Each new utterance starts a fresh action history on the current page. For follow-up questions the same Qwen model first updates the requested view from the previous criteria and final transcript. The terminal prints the resulting `goal` before action selection. A correction can retain an earlier condition even if its click was interrupted. Resetting the view or starting an edit clears this memory. Edits use the user's original transcript. The app supplies no field names or values to the resolver.

Try “Mi mostri le fatture da pagare per marzo?” and then “Anzi no, quelle pagate” while the first action is running. Look for both conditions in the new goal and on the page. Run `QWENDIVE_LIVE=1 .venv/bin/python -m unittest tests.test_live_voice.CorrectionReplay` to replay the three recorded and abbreviated corrections with the Spark and isolated WebKit. It injects final transcripts after the first click and never opens the microphone.

The Mac in this experiment already has the optional dependencies and [Italian Vosk model](https://alphacephei.com/vosk/models/vosk-model-small-it-0.22.zip) inside the local virtual environment. For a fresh installation, first follow the project Python setup. From the repository root, run the following with the existing Qwen tunnel on port 18895.

```sh
.venv/bin/python -m pip install -r requirements-voice.txt
mkdir -p .venv/models
curl -fL https://alphacephei.com/vosk/models/vosk-model-small-it-0.22.zip -o .venv/models/it.zip
echo "9ec65e75861d1c6c2e457cccd932705340dcdf233f5b239f00733b4de0bf3267  .venv/models/it.zip" | shasum -a 256 -c - && unzip -qn .venv/models/it.zip -d .venv/models
.venv/bin/python -m lab.live_voice --demo
```

The demo uses the installed Italian Alice voice. It synthesizes two WAV clips into a temporary directory, deletes them and streams their concatenated PCM at wall-clock speed. For a recording of your own, use `--wav path/to/file.wav` with uncompressed mono 16 kHz signed 16-bit PCM. The microphone is enabled only with `--mic`. Use `--seconds 60` to set the listening window from 1 to 600 seconds. The time limit cancels outstanding actions and discards an unfinished utterance. A request already running may take longer to return.

Vosk processes 40 ms blocks on the Mac. No microphone audio is saved or sent by the client. The terminal prints the recognized text. Partial and final text plus current WebKit screenshots go to the Spark. The Mac stores event timings, model actions, final-turn screenshots and observed test data under `results/web/speech-*/`. Microphone mode omits transcript and preview text from the event file. Model action labels can still reflect those words. This mode does not capture other windows or use system-wide clicks.

The visual loop samples the page on speech updates and between actions. It keeps only the newest pending partial transcript. Final utterances update context in order. Only the current final can issue clicks. A fresh final transcript starts the existing screenshot-only loop. After a finalized utterance, two consecutive blocks above an RMS threshold of 400 PCM units or a new recognized hypothesis invalidate pending decisions. This is a simple acoustic guard. Loud background sounds can interrupt, and quiet speech can be missed. No keyword detector decides what the user meant. The model still owns action selection. Inspect `observed.json` and the turn traces to score arbitrary goals. Process exit 0 only indicates that a final turn was attempted.

## Continuous capture and local changes

Add `--stream` to `--window` or to the live check to keep one ScreenCaptureKit stream open. This requests up to 60 frames per second, retains only the latest pending frame and ignores `--interval-ms`. The client checks the owner and bounds every 200 ms, including when a static window stops delivering frames. Inference still uses ordinary HTTP responses.

Add `--delta` to either live capture method to compare the latest image with the last accepted decision on a 128×96 grid. For one compact change, the client proposes the center and sends a padded crop to Qwen. The one-token grammar accepts `C` to show the proposed point, `W` to hide it, or `?` to request full localization. The client uses full localization at startup, for competing changes, changed boxes smaller than 64×24 inference pixels, uniform areas, insufficient margins, an earlier target outside the change or an invalid answer. The log shows the final route. A crop can omit context and the geometric center can miss a small control. Keep the pointer virtual.

With `--delta --anchor` the client keeps one full-frame exchange in memory. It resends that image, its prompt and the original answer before each new crop. A full localization replaces the reference. The server may reuse the unchanged prefix. The timed log reports cached and total prompt tokens for the final request. This costs more network bandwidth and the reference can be outdated. It is an experiment with the existing model, with no background upload or separate setup request.

```sh
python3 mac/live_check.py --stream --max-edge 640
python3 mac/live_check.py --stream --delta --max-edge 640
python3 mac/live_check.py --stream --delta --anchor --max-edge 640
python3 mac/live_check.py --stream --delta --max-edge 640 --challenge
swift mac/qwendive.swift --check-fixtures
```

The challenge introduces a button labeled **Continuo**, changes it to **Continua**, adds unrelated text, moves the target, changes it to **Continui**, then leaves only a **Continua** heading. A failed prediction makes the check exit nonzero. Timed crop requests include a random frame number before the image to discourage identical-prefix cache hits.

The fixture check sends the bundled Spark Flow images at a 720 px long edge over the tunnel, with no window capture or overlay. For each query it also simulates uncovering an annotated control or distractor and runs the change detector. A fallback uses the full-image prediction. This tests correctness on known regions and exits nonzero on errors. It cannot measure live localization speed.

## Small controls and native detail

```sh
python3 mac/live_check.py --stream --delta --micro --max-edge 640
python3 mac/live_check.py --stream --delta --micro --adaptive --max-edge 640
python3 mac/live_check.py --stream --delta --adaptive --challenge --max-edge 640
swift mac/qwendive.swift --check-fixtures --adaptive
```

`--micro` replaces the welcome screen with a table. An 80×26 pt button appears in rows one, three and two, separated by empty states. Choose either this sequence or `--challenge`.

With `--window`, add `--adaptive` to `--delta` to capture the selected window at its backing scale up to a 4,096 px long edge. Compared with standard capture, this uses more local memory and can take longer. The client compares 256×192 thumbnails, groups nearby changes and looks for enclosing edges to recenter label-only changes. It extracts the padded crop from the original capture. The crop can exceed `--max-edge`, which caps only full-image requests in this mode. Distant changes, blank areas and insufficient margins can still trigger full localization. Timing logs show crop dimensions when attempted.

For `--check-fixtures --adaptive`, the full-image control stays at 720 px and the simulated transition uses the original screenshot. The fixture check uses the ordinary prompt without the random number used for live timing. See the [experiment report](../results/precision.md) for limitations.

## Privacy and behavior

Use a non-sensitive test window. ScreenCaptureKit can see its contents even behind other windows. Keep it unobscured because the floating pink dot can appear above other apps. The dot ignores clicks. The script never moves the system pointer, clicks, types, records audio or writes screenshots to disk.

The script sends the chosen replay image or PNGs of the selected window to `http://127.0.0.1:18895/v1/chat/completions` using the existing HyperFlare tunnel and `Qwen4-35B-A3B`. The tunnel forwards images to its backend. Check that destination and its retention settings before use. The client refuses redirects and optionally reads `QWENDIVE_API_KEY` for bearer authentication.

Live mode applies the size cap during capture. A thumbnail comparison skips near-duplicates. One request runs at a time and only the newest pending frame survives. A changed image or resize hides the dot and invalidates earlier replies. The stream can follow a window when only its position changes. The dot also hides on `W`, errors or a second without a fresh sample or stream geometry check. Replies aged three seconds or more are discarded.

Both modes print fresh results with inference time in milliseconds, including PNG encoding, the network round trip and reply parsing. Live mode also prints frame-to-result time from capture start through the parsed reply, including thumbnail comparison and any wait behind an earlier request.

`W` hides the dot and `C x y` places it using 0–1000 coordinates from the top left. Predictions can be wrong. Small changes can evade thumbnail comparison, and animations or frequent resizing can invalidate every reply. The offline test covers parsing, proportional sizing, display coordinates, thumbnail comparison and freshness rules. It does not exercise permissions, capture, overlay rendering or inference.

## Timed test window

With the tunnel ready and Screen Recording access granted, run from the repository root with Python 3.9+ (standard library only).

```sh
python3 mac/live_check.py
```

The check opens its own 720×450 Taccuino window and passes only its printed ID to the live client for 14 seconds. The window ignores clicks and closes at 16 seconds. Keep it unobscured. The initial absent scene includes client startup. `Continua` appears at 3, 7 and 11 seconds in different positions and disappears at 5, 9 and 13 seconds. A small label in the lower-left corner shows a random code for each run and a counter that advances only when the scene changes (1/7 through 7/7). This limits backend cache hits from identical screenshots across scenes and runs.

The runner sets `QWENDIVE_TIMING=1` in both scripts to log system uptime. Each delay runs from the latest target draw through showing or hiding the dot. A visible scene requires a point inside the logged normalized box, an absent scene requires `W`. Any incorrect or missing result or process failure exits nonzero.
