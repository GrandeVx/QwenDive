![QwenDive. Screen and voice travel from a Mac to separate encoders on GB10. One Venus decoder returns captions and proposed actions.](assets/architecture.svg)

# QwenDive

**Can one local model keep up with a conversation while the screen changes underneath it?**

QwenDive is an experimental inference server and Mac client. You can speak, change what's on screen, interrupt the answer and ask the model to point. In a separate practice window it can also propose edits. The project takes its interaction goal from [OpenAI Skydive](https://openai.com/index/meet-skydive/). This is an independent implementation using open weights. We have no access to Skydive's internal architecture.

[Try it](#try-it) · [Italian quick start](docs/italiano.md) · [How it works](docs/design.md) · [All experiments](results/README.md) · [Server protocol](realtime/README.md)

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

## How fast is continuous?

![Live profiles send 20 ms samples, encode 100 ms of speech at a time and take a decision every 500 ms.](assets/timing.svg)

Audio streams throughout a session. The visual input consists of changing screenshots, up to five per second. The server can encode speech while processing an image. Every fifth acoustic step it commits a multimodal unit to the language model. Short visual changes can disappear between decisions. One decision can produce silence, more text or the end of a reply.

### Measurements on GB10

| Question | Observed result | What was timed |
|---|---|---|
| [Can speech enter the model earlier?](results/audio-encoder.md) | 510.3 → **109.3 ms** | Median projected availability of the first acoustic token, moving from 500 to 100 ms input chunks |
| [Does the KV layout matter?](results/gb10.md) | 401 → **297 ms** | Median serial round trip over 137 matched one-second packets, dynamic KV versus fixed KV with FlashAttention |
| [Can vision and speech overlap?](results/flow.md) | 73 → **11** rewrites | Changes to the open language prefix in a 16-second motion replay. Total measured prefill fell from 11.52 to 5.46 seconds |
| [When does an answer appear?](results/flow.md) | **4.20 s and 1.94 s** | End of voiced input to the expected name reaching the Mac, two questions in that Flow replay |
| [Does more detail solve pointing?](results/density.md) | **14/15** correct numbers, **0/15** valid points | Paired reading and pointing requests across five visual budgets, three layouts each |

These are separate experiments. Packet latency excludes time spent speaking. The first acoustic token is an internal representation. The last two rows are closer to the experience a person notices. [Read the evidence and limitations for every study](results/README.md).

## Why Venus in a project named QwenDive?

We started with Qwen4 and a separate speech recognizer. That branch remains useful for measuring screenshot grounding, action sequences and transcript revisions. [Realtime-Venus-Omni](https://huggingface.co/inclusionAI/Realtime-Venus/tree/4446d79ab89d0fbe8e1ded7ef69bce8183bfcad7) gives us native audio input, visual features, listening decisions and access to the decoder state. We can change how work is scheduled while holding the weights fixed.

The long-term deliverable is the runtime and a set of repeatable tests for the next multimodal model. A replacement still needs an adapter for its processor, cache layout, turn markers and cancellation semantics. [Engineering review and roadmap](docs/design.md).

## Find your way around

| Path | Purpose |
|---|---|
| [demo.command](demo.command) · [setup.sh](setup.sh) | One launcher and provisioning for the two machines |
| [desktop.py](desktop.py) · [studio.py](studio.py) · [mac/](mac/) | Capture, session control, Swift UI and the isolated action surface |
| [realtime/](realtime/) | Private SSH transport, service, scheduler, Venus adapter and GPU experiments |
| [fixtures/](fixtures/) · [tests/](tests/) | Fictional applications, attributed reference images and regression tests |
| [lab/](lab/) · [omni/](omni/) · [patches/](patches/) | Replay tools, shared model loader, MiniCPM-o and experimental HyperFlare patches |
| [results/](results/README.md) · [EXPERIMENTS.md](EXPERIMENTS.md) | Measurements, failures, selected traces and earlier Qwen launch instructions |

Run `.venv/bin/python -m unittest discover -v` from the root. Use [the synthetic Studio replay](results/studio.md) to check a model without recording a person. GPU and microphone tests are separate from the offline suite.

[Freedive](https://github.com/AnshKanyadi/freedive) and [DwarfStar](https://github.com/antirez/ds4) inspired the project presentation and the emphasis on hardware-specific measurement. Model weights are downloaded separately and remain subject to the [upstream terms](https://huggingface.co/inclusionAI/Realtime-Venus). The [Spark Flow screenshots](fixtures/spark-flow/) retain their own attribution.
