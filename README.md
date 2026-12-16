![QwenDive. Screen and voice travel from a Mac to separate encoders on GB10. One Venus decoder returns captions and proposed actions.](assets/architecture.svg)

# QwenDive

**Can one local model keep seeing and hearing the world while it decides what to do?**

QwenDive is a research project building a realtime audio and video inference engine inspired by [OpenAI Skydive](https://openai.com/index/meet-skydive/). The aim is to give a multimodal model a continuous, synchronized view of what the user sees and says, even during generation. The model should decide when to wait, answer, act or change course. The Mac app is our test environment.

We are developing the runtime on NVIDIA GB10 with Realtime-Venus-Omni. We want the infrastructure and replay tests ready for an open-weight model capable of closing the gap with [GPT‑6.1 Terra](https://deploymentsafety.openai.com/gpt-6-1-terra/introducing-skydive).

[Try it](#try-it) · [Italian quick start](docs/italiano.md) · [Engineering review](docs/design.md) · [All experiments](results/README.md) · [Server protocol](realtime/README.md)

## Why work on inference?

[OpenAI reports](https://openai.com/index/meet-skydive/) that Skydive reacted to new visual information and clicked **17× faster on Default and 26× faster on Fastest** than the previous ChatGPT computer-use implementation on Fast. Both used GPT‑6.1 Terra. That same-model comparison motivates our research into how much latency comes from the system surrounding the model.

| System | How input reaches the model | How actions reach the screen |
|---|---|---|
| [Skydive](https://openai.com/index/meet-skydive/) | Live desktop video continues during actions. Speech enters GPT‑6.1 Terra as audio tokens. | The agent can click, type, navigate and annotate while the user gives feedback. |
| [Freefall](https://github.com/walidboulanouar/freefall#how-it-works) | Changed screenshots and partial transcripts feed a planner and a fast decision model. | A safety gate checks streamed commands before the Mac executor acts. |
| [Open Skydive](https://github.com/Valen-Team/open-skydive/blob/main/docs/performance.md#duplex-controls) | Local speech recognition supplies partial transcripts alongside screenshots. | A controller can release a stable spoken step early. Dual mode adds independent checks. |
| **QwenDive today** | One local model receives native audio and changed screenshots. Its encoders run independently and share one ordered language history. | The Mac previews coordinates. A separate control launcher offers real clicks and field edits after individual approval. |

The table compares documented approaches. OpenAI’s internal scheduler and cache design are unknown to us. The speedups above are OpenAI’s own measurements. We have no head-to-head benchmark.

### Where intelligence belongs

**The model interprets intent. The runtime manages time, state and execution.** For example, “Actually, the paid ones” should change the status while preserving the month from the previous request. That interpretation belongs in the model.

[Open Skydive’s voice controller](https://github.com/Valen-Team/open-skydive/blob/main/desktop/voice-flow.mjs) uses regular expressions for English and Mandarin clause boundaries and exceptions to early execution. Each new language or phrasing adds coverage work. QwenDive’s live Venus path sends the audio itself. It has no transcript parser, keyword list or per-app rules for deciding what a user means. The runtime still checks command syntax, coordinates and frame freshness. **Language coverage depends on the model.** Our current prompts and evaluations focus on English.

> **Research status** — The streaming pipeline works on our Mac and GB10 host. Visual grounding is unreliable. In the [five-request Studio test](results/studio.md), Venus read the number **742** correctly, pointed outside the requested field, missed both interactive targets and changed “Call Maya” to “Call my colleague”. The scripted replay shows what the interface can execute. Live mode shows what the model can actually do.

## Try it

### In a browser, without a GPU

Open [fixtures/studio/index.html](fixtures/studio/index.html) **from your local copy** and press **Play demo**. No installation, microphone, login or network connection is needed. The tour points at a field, writes a draft, adds a task and pins a note. Try typing `NOTE|Review the photos` or `ERASE` in the command box. Reset or reload to start over.

On macOS, double-click [demo.command](demo.command) for the launcher. Each option is also a shell command.

| Command | What it does | What reaches the Spark |
|---|---|---|
| `./demo.command offline` | Opens the interactive scripted tour | Nothing |
| `./demo.command check` | Checks the five actions in a local WebKit window | Nothing |
| `./demo.command doctor` | Loads both profiles and checks the connection | Handshake and configuration |
| `./demo.command studio` | Runs Venus in the fictional Harbor Journal workspace | That page's pixels and microphone audio |
| `./demo.command desktop` | Shows captions, local notes and a virtual pointer over one display | The selected display and microphone audio |

### Native GB10 runtime

The [native inference path](native/README.md) runs speech, vision, scheduling, memory and generation in C++ and CUDA on the Spark. The Mac app uses the same Swift controls and Python transport. Python converts the checkpoint once. The native worker starts directly over SSH and releases its GPU memory when the session ends.

After provisioning below, run `bash native/install.sh` once on the Mac. Choose **6** or **7** in the launcher, or run `./demo.command native-studio` or `./demo.command native-desktop`. The two original modes keep the reference backend. Read the [end-to-end measurements and failed tasks](results/runtime.md) before relying on model output.

### Talk about the screen

After [installing the synchronized workers](native/README.md#synchronized-mac-control), open [the synchronized launcher](mac/native-sync.command). **Conversazione · Solo lettura** starts a read-only session when you share. It sends the selected display and microphone audio directly to Venus on your Spark. Ask questions in English. Answers can be wrong, delayed or incomplete. Stop sharing to switch to **Controllo Mac · Sincronizzato** for individually approved actions. See the [replay results](results/sync.md#conversation-and-control).

### Control your Mac

Open [Controllo Mac](mac/native-actions.command) or run `./demo.command native-actions` after installing the current native worker. Select a display and press **Condividi e parla**. The app needs Screen Recording, Microphone and Accessibility permissions for Terminal. The entire selected display and microphone audio go to your Spark.

Venus can propose a single click or replacement text in a standard editable field. Review the pink target and the exact text. **Esegui clic** or **Sostituisci testo** affects real apps. **Scarta** discards one proposal. **Ferma** or Escape stops the session. A click may have irreversible effects. Grounding is unreliable. Keep sensitive data off the selected display.

The [continuous observer](mac/native-continuous.command) selects **Autonomo · 500 ms**. Both launchers use a continuous media history and let Venus decide every 500 ms, including during speech and silence. Only the control launcher can send real actions. The older adaptive mode is still selectable for [comparison](results/continuity.md). See the [runtime guide](native/README.md#mac-control) for limitations.

### With a Mac and a Spark

Tested with macOS, Swift, Python 3.9 and an NVIDIA GB10 machine running the NVIDIA PyTorch 26.07 container. Use macOS 14 or newer with Xcode Command Line Tools. The remote Linux account needs Python 3.9+, curl, Docker with GPU access and permission to pull the NVIDIA image. Allow **20.1 GB for the checkpoint alone**, plus space for the container, wheels and runtime. See [installation and trust boundaries](docs/setup.md) before first use.

```sh
git clone https://github.com/GrandeVx/qwendive.git
cd qwendive
bash setup.sh mac
./demo.command check

# Replace the example with your trusted SSH destination. Verify its host key first.
printf '%s\n' user@my-spark > .omni-host
bash setup.sh spark
./demo.command doctor
./demo.command studio
```

Wait for **Avvia microfono** and press it within 40 seconds. Speak in English. Ask one thing at a time and watch the caption above the page. Try “How many subscribers are there?”, “Point to the New task field”, “Write Call Alex in the New task field”, “Click Add task”, or “Pin a note saying Call Maya”. **Termina** stops sharing. The model receives audio directly. Replies are text and visual actions. Voice synthesis is disabled.

Studio executes only completed commands inside its own local page. The host checks for changed pixels and new speech before applying an action. A wrong coordinate can still activate the wrong control. The separate **Desktop** mode never clicks or types into your apps. Check notifications and sensitive content before sharing a display. See [the demo guide](docs/setup.md#using-the-two-live-modes).

## How continuous is the input?

![Live profiles send 20 ms samples, encode 100 ms of speech at a time and close a multimodal unit every 500 ms.](assets/timing.svg)

**Live HD and Studio ingest both streams during generation. The decoder sees a sampled history.**

- **Audio** travels directly to the model’s speech encoder as consecutive 20 ms PCM packets, including silence. Five packets form one 100 ms acoustic step. There is no speech-to-text stage.
- **Video** comes from a live ScreenCaptureKit stream on desktop or WebKit snapshots in Studio. The Mac sends up to five changed PNG frames per second. Newer frames can replace pending ones. At each 500 ms boundary, at most one screen observation enters the decoder’s history.
- **Generation** is partly controlled by the runtime. While speech is active, or when no spoken request is pending, the current policy forces listening. A silent screen change alone cannot trigger a reply. New speech can interrupt an answer even if it is an unrelated remark.

In a [one-second scheduler test](docs/design.md#one-second-through-the-scheduler), a banner appeared at 200 ms and vanished at 400 ms. The scheduler received all three frames and selected only the page without the banner. In a separate [16-second GB10 replay](results/flow.md), the client offered 80 distinct images and the writer selected 32 observations. Preserving short events and letting the model decide when to respond are open research problems.

### Measurements on GB10

| Question | Observed result | What was timed |
|---|---|---|
| [Can speech enter the model earlier?](results/audio-encoder.md) | 510.3 → **109.3 ms** | Median projected availability of the first acoustic token, moving from 500 to 100 ms input chunks |
| [Does the KV layout matter?](results/gb10.md) | 401 → **297 ms** | Median serial round trip over 137 matched one-second packets, dynamic KV versus fixed KV with FlashAttention |
| [Can vision and speech overlap?](results/flow.md) | 73 → **11** rewrites | Changes to the open language prefix in a 16-second motion replay. Total measured prefill fell from 11.52 to 5.46 seconds |
| [When does an answer appear?](results/flow.md) | **4.20 s and 1.94 s** | End of voiced input to the expected name reaching the Mac, two questions in that Flow replay |
| [Does more detail solve pointing?](results/density.md) | **14/15** correct numbers, **0/15** valid points | Paired reading and pointing requests across five visual budgets, three layouts each |

These are separate experiments. Packet latency excludes time spent speaking. The first acoustic token is an internal representation. The last two rows are closer to the experience a person notices. [Read the evidence and limitations for every study](results/README.md).

### First native GPU experiment

We compiled [two CUDA kernels for the Venus feed-forward block](native/README.md) on GB10. For single-token inputs, one layer took 1.56 ms in PyTorch BF16, 1.23 ms in native BF16 and 0.59 ms with FP8 weights. The weight-only kernel saved **8%** over the full serial replay. The existing PyTorch FP8 path finished that replay faster overall because it also covers prefill. All variants passed 11 checks, with some answers moving to different audio blocks. [Timing, memory and behavioral differences](results/native.md). The live service keeps its original backend.

## Why Venus in a project named QwenDive?

We started with Qwen4 and a separate speech recognizer. That branch remains useful for measuring screenshot grounding, action sequences and transcript revisions. [Realtime-Venus-Omni](https://huggingface.co/inclusionAI/Realtime-Venus/tree/4446d79ab89d0fbe8e1ded7ef69bce8183bfcad7) gives us native audio input, visual features, listening decisions and access to the decoder state. The weights download separately under the [upstream terms](https://huggingface.co/inclusionAI/Realtime-Venus).

The long-term deliverable is the runtime and a set of repeatable tests for the next multimodal model. A replacement still needs an adapter for its processor, cache layout, turn markers and cancellation semantics. [Engineering review and roadmap](docs/design.md).

## Find your way around

| Path | Purpose |
|---|---|
| [demo.command](demo.command) · [setup.sh](setup.sh) | One launcher and provisioning for the two machines |
| [desktop.py](desktop.py) · [studio.py](studio.py) · [mac/](mac/) | Capture, session control, Swift UI and the isolated action surface |
| [realtime/](realtime/) | Private SSH transport, service, scheduler, Venus adapter and GPU experiments |
| [native/](native/) | C++/CUDA GB10 runtime, offline weight conversion and isolated operator replays |
| [fixtures/](fixtures/) · [tests/](tests/) | Fictional applications, [Spark Flow screenshots and license](fixtures/spark-flow/) and regression tests |
| [lab/](lab/) · [omni/](omni/) · [patches/](patches/) | Replay tools, shared model loader, MiniCPM-o and experimental HyperFlare patches |
| [results/](results/README.md) · [EXPERIMENTS.md](EXPERIMENTS.md) | Measurements, failures, selected traces and earlier Qwen launch instructions |

Run `.venv/bin/python -m unittest discover -v` from the root. Use [the synthetic Studio replay](results/studio.md) to check a model without recording a person. GPU and microphone tests are separate from the offline suite.
