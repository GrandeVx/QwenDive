# MiniCPM-o on the Spark

This experiment uses [MiniCPM-o 4.5 at the pinned revision](https://huggingface.co/openbmb/MiniCPM-o-4_5/tree/fb09628e98b1f55d8d5b863e0eccfcdd11bff499). The Mac sends a sequence of synchronized pairs over one SSH connection. Each pair contains a 16 kHz PCM block and a full screenshot of the fictional invoice window taken at the end of the block. The agent sees no page data, transcript, case name or scoring target. The original PyTorch duplex implementation maintains its own audio and language caches. Output is text only. No Qwen service, Vosk recognizer, second model or microphone is required for the suite.

## Setup

Use the existing project environment on macOS with Pillow and the Swift interpreter. Install sounddevice from the voice requirements only for live microphone input. On the Spark, use Docker with GPU access and the NVIDIA PyTorch 26.07 image. The checkpoint takes 18.74 GB on disk. Allow additional memory for the model, context, temporary tensors and any other running workloads. The setup downloads third-party Python and model code. Review the pinned revision before running it.

From the project root on the Mac, set `OMNI_HOST` to an SSH destination. The initial download and dependency installation are only needed once on a fresh machine.

```sh
export OMNI_HOST=user@host
ssh "$OMNI_HOST" 'bash -s' < omni/setup.sh
scp omni/run.sh omni/worker.py omni/grammar.py omni/conversation.py "$OMNI_HOST:qwendive-omni/work/"
```

To bind only the checkpoint download to the Spark's Wi-Fi interface, use `ssh "$OMNI_HOST" 'OMNI_INTERFACE=wlP9s9 bash -s' < omni/setup.sh` instead of the setup line above. Check the interface name on another host.

The worker runs as the SSH user, without container networking, with read-only model, dependency and code mounts. Each session starts one temporary container. EOF releases it. No listener or tunnel is required. The model's optional speech synthesis module is disabled, including a redundant initialization in its duplex wrapper.

## Run

```sh
.venv/bin/python -m lab.omni_check --suite --execute --output results/web/native-run
.venv/bin/python -m lab.omni_check --suite --scene correction --period 1000 --execute
.venv/bin/python -m lab.omni_check --suite --grammar --period 1000 --execute --clips-from results/web/native-run --output results/web/grammar-run
.venv/bin/python omni/report.py results/web/native-run results/web/grammar-run
.venv/bin/python -m lab.omni_check --wav example.wav --period 500
.venv/bin/python -m lab.omni_check --mic --seconds 20 --period 1000 --grammar --execute
```

The first command compares 1000, 500 and 250 ms on six scenarios. Silence, a single filter, two filters, a change of mind, cancellation and a follow-up after three seconds each get a new session and ledger. The Mac synthesizes the same Italian audio once with Alice. A separate transcription check scores word edits on the distinct clips. A separate whole-instruction check asks the same model to describe the final intent given the speech and initial screenshot. Neither response enters the streaming prompt. Speech timing is measured in replay samples, with silence at the end to allow multiple actions. WAV input must be mono signed 16-bit PCM at 16000 Hz and at most 60 seconds long.

With `--mic` or [the launcher](../mac/omni-live.command), wait for the microphone message before speaking. Only the test window and raw speech go to the Spark. The Mac does not write recorded audio, although generated text in the logs can include spoken words. Use fictional data. Ctrl-C ends the session. Without `--execute`, proposed clicks are logged only. No commands can control other windows. `--smoke` exercises the GPU path with reduced randomly initialized layers, rejects clicks and microphone input and cannot measure model quality.

With `--grammar`, each generation step selects the highest logit among the allowed single-token continuations. The model still selects native listen or speak, then the action and each coordinate digit. The grammar supplies the syntax and the duplex delimiters. This changes the output distribution. A valid action can still be wrong.

The microphone launcher uses this experimental grammar and permits clicks only inside the fake ledger after the first audio peak. On the tested Spark the cold start took about two minutes, plus about ten seconds to prepare a session. The microphone stays off during setup. [See the measured results](../results/omni.md) before trying the demo.

## Measurement

Each trial pairs frames and audio at real time, queues units in order and measures backlog separately. No audio is discarded to improve timing. A microphone overrun or an eight-second microphone backlog aborts the run. Compact actions must be complete within one output unit. Only strict `C x y` on a still-current screenshot can reach the WebKit test window. The Mac maps normalized coordinates in 0..1000 to the actual viewport. An audio peak of at least 800 on the PCM16 scale invalidates older pending actions and unlocks clicks after `F`. This simple energy check is sensitive to background noise. It never interprets language. `W`, `B`, native listen, partial output and invalid text generate no clicks.

The runner writes under `results/web/omni-*`. The JSON summary separates recognition, whole-utterance intent, exact ledger state and the model's completion claim. Scores check the filters, records, audit log and visible subset before and after reload. Idle and cancellation also reject click attempts. The per-unit trace includes raw output, prefill and decode wall times synchronized with CUDA, audio and image token counts, queue delay and request time. Request time includes encoding, SSH and inference. Lag measures from the scheduled end of an audio block through local handling of its reply. It excludes time spent collecting the block. A late reply exceeds another full block of lag. Startup and prompt setup are separate. Measured values include contention from other work on the Spark. Each period is an experimental inference setting, with no change to the model weights or training.

## Realtime-Venus observation demo

Open [venus-live.command](../mac/venus-live.command) on the configured Mac. It shares the [realtime inference service](../realtime/README.md) with the desktop client. Cold start after selecting the microphone takes about two minutes. The service uses the [pinned Omni checkpoint](https://huggingface.co/inclusionAI/Realtime-Venus/tree/4446d79ab89d0fbe8e1ded7ef69bce8183bfcad7) and the shared MiniCPM worker dependencies. Set `OMNI_HOST` only for an equivalent trusted host.

Select **Avvia microfono** in the demo window within ten minutes. The session lasts three minutes. **Termina** closes the session early. Ctrl-C in Terminal also exits. Allow Terminal microphone access if macOS asks. The demo sends one second of raw 16 kHz microphone audio and one Northbank screenshot per unit. It uses no external transcription, invokes no actions and shows text responses above the page. The caption and microphone controls are excluded from the images. The client keeps no recordings or caption history after exit. The terminal prints aggregate timings on normal completion.

- Say “Who is the first customer?” Then choose **Hide list** and ask “What was that name again?”
- Choose **Reset**. Say “Watch the first row. Tell me the new name only when it changes.” Pause, then choose **Move first to last**.
- Say “Who is the first customer? Actually, I mean the last one.”

For a microphone-free check run `.venv/bin/python -m lab.venus_live --check` from the project root. It opens the local fixture, sends synthetic English audio together with snapshots and checks the first name in the answer. The expected name is only used for scoring on the Mac.
