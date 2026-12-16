# Installation and live use

[Project home](../README.md) · [Technical notes](../realtime/README.md) · [Italian guide](italiano.md)

## Before connecting

The [offline workspace](../fixtures/studio/index.html) runs directly from disk. For the live client, use a Mac with a microphone, macOS 14+, Swift and Python 3.9+. Run commands from the repository root. Finder launches use the same local configuration. If executable permissions were lost in a ZIP file, use a Git clone.

```sh
bash setup.sh mac
./demo.command check
```

The installer creates a local virtual environment with Pillow and sounddevice and runs the Swift pointer self-test. The check opens a temporary WebKit window, exercises the action interface and closes it. Neither step starts the microphone. The interactive Studio workspace occupies 960 × 550 points plus a status panel. Use a display with sufficient space.

## Provision a trusted GPU host

The tested path uses the NVIDIA GB10 platform with NVIDIA Container Toolkit, Docker, the NVIDIA PyTorch 26.07 image, Python 3.9+, Bash, flock, curl and an SSH server. Both machines need network access for first installation. The GPU operator can read the media you share. Use a host and account you trust. Docker access carries significant privileges.

1. Configure an SSH key or agent and verify the host key independently. The launchers use batch mode. An SSH alias works for nonstandard ports.
2. Save the destination locally and check GPU access. Replace the example before running it.

```sh
printf '%s\n' user@my-spark > .omni-host
source realtime/host.sh
ssh -o BatchMode=yes "$OMNI_HOST" 'nvidia-smi && docker info >/dev/null'
```

3. Review [the dependency pins](../realtime/setup-spark.sh), [the downloader](../realtime/checkpoint.py), [the container mounts](../realtime/start.sh) and the [pinned model code](https://huggingface.co/inclusionAI/Realtime-Venus/tree/4446d79ab89d0fbe8e1ded7ef69bce8183bfcad7). Transformers uses `trust_remote_code=True`. The loader executes Python from the verified checkpoint. The NVIDIA image supplies the base dependencies. Its tag and the additional wheel versions are pinned by name, without a full transitive hash lock.
4. Install once, then check the service.

```sh
bash setup.sh spark
./demo.command doctor
```

Provisioning installs wheels under `~/qwendive-omni/deps`, fetches the Omni subtree and supporting files under `~/qwendive-venus`, and copies the service to `~/qwendive-realtime`. Reserve these paths for the experiment. The weights and repository files total about 20.1 GB, excluding the image. The downloader checks upstream LFS SHA-256 or Git blob hashes and supports partial downloads. Inspect a mismatched file before retrying. No Qwen server or transcription app is needed.

The GPU worker runs without IP networking and serves one session over a Unix socket. SSH carries the protocol. Code, model and dependency mounts are read-only during inference. First load can take several minutes. Doctor starts both profiles sequentially. An already provisioned machine only needs `bash realtime/install.sh` for service source updates. Let the previous worker expire first, about 15 idle minutes. Reinstalling files does not hot-reload a running Python process.

For command-line probes run `source realtime/host.sh` in the current shell. The ignored `.omni-host` is read by launchers. An exported `OMNI_HOST` takes precedence. The fallback is an SSH alias named `qwendive-spark`.

## Native Mac session

After provisioning the Mac and Spark above, reserve another 20 GiB plus temporary space on the Spark. Wait for any active Python GPU worker to exit. Run each installation once from the repository root. Skip installed steps. If the two 500 ms workers already work, install only `dialogue-1s`.

```sh
bash native/install.sh
bash native/diagnostics/run.sh revision --install
bash native/install-sync.sh dialogue-1s
bash native/install-sync.sh dialogue
bash native/install-sync.sh
./demo.command sync
```

The [native guide](../native/README.md#synchronized-mac-control) explains the profiles. The installer compiles the worker on the Spark. Each launch opens a private SSH session. No public endpoint is required.

Select a display and press **Condividi e parla**. The entire display, including notifications, and the microphone stream reach your Spark. Terminal needs Screen Recording and Microphone permissions. Local desktop logs contain counters, timings and signal levels. They omit the audio, images and answers. Use fictional data for research scripts, which can retain inputs and outputs.

Start in read-only conversation mode. Speak in English and watch the text panel. **Ferma** stops sharing. Switching profiles starts a new session. Control mode also needs Accessibility. Inspect the pink target and the exact replacement text. **Esegui clic** and **Sostituisci testo** affect real apps. A replacement overwrites the field. **Scarta** dismisses a proposal and Escape stops control.

## Using the two live modes

The following commands use the original Python reference service.

### Studio

Run `./demo.command studio`. Wait for **Avvia microfono** and press it within 40 seconds. Allow microphone access for the launching app if prompted. Only the local WebKit page is captured. The controls above it and the pointer are excluded. The model receives pixels and audio without DOM labels, element bounds or a transcript. It can ask questions or return one command at a time. The executor uses ordinary page hit testing. It never searches for a better target. A visible pointer marks the proposed position even when an edit misses.

| Completed reply | Effect in this fixture |
|---|---|
| `POINT\|x\|y` | Show a temporary pointer |
| `WRITE\|x\|y\|text` | Replace the draft at that position, up to 96 characters |
| `CLICK\|x\|y` | Activate a local button or focus the draft |
| `NOTE\|text` | Replace the pinned note, up to 120 characters |
| `ERASE` | Clear the note |

Both axes use integers from 0 to 1000 starting at the top left. Text is literal. Incomplete commands, changed frames or newer speech can prevent execution. The check and the UI update are separate operations. The page has fictional, disposable state. **Termina** or Ctrl-C ends the session. Restart to reset the conversation.

### Desktop

Run `./demo.command desktop`. Select a display, leave **Live HD · puntatore** selected, then press **Condividi e parla**. macOS may require Screen Recording and Microphone access for Terminal. Use **Ferma** to stop and **Nuovo contesto** to reset conversation state. **Fissa risposta** and **Rimuovi ultima** manage local notes. The separate experimental voice-note profile accepts model note commands. The desktop pointer is an overlay. This launcher is observation only. The separate [Mac control launcher](../mac/native-actions.command) requires Accessibility and the [updated native worker](../native/README.md#mac-control). Each confirmed click or edit acts in a real app.

The entire selected monitor, including notifications and other windows, can reach the GPU host. System playback audio is excluded. The two launchers write timing, counters, audio levels and lengths under ignored `results/web/realtime/`. They do not save live audio, screenshots or caption text there. Research runners have different policies and can save screenshots, text and traces. Use fictional data for those.

## If something fails

- **No model needed** — open the HTML file directly. Its offline tour has fixed actions and works without Python.
- **Connection or cold start** — check batch SSH, then inspect `docker logs --tail 40 qwendive-realtime` on the host. A busy session must end before a new one can start.
- **Audio with no reply** — check input permissions, try a short English question and pause. Noise can rearm the interruption detector. Reset context if the model remains silent.
- **No pointer** — a spoken answer about a location can arrive without valid coordinates. Run `./demo.command check` to distinguish executor problems from model errors. [Studio evidence](../results/studio.md).
