# Replay tools

Run from the repository root after [setup](../docs/setup.md). These probes use fictional screens and synthesized speech. The launcher for the Mac client is [demo.command](../demo.command).

- **Fidelity** — run `bash native/diagnostics/fidelity.sh` with both Venus runtimes installed and the Spark idle. It replays 18 English questions in one continuous session and compares the two [free generations](../results/fidelity.md).
- **Native runtime** — [session timing](../native/diagnostics/sync.py), [grounding](../native/diagnostics/grounding.py), [dialogue](native_dialogue.py) and [Studio](native_studio.py). See [native setup and probes](../native/README.md).
- **Reference runtime** — [multi-turn replay](realtime_check.py), [audio](audio_check.py), [precision](precision_check.py), [motion](stream_check.py) and [visual density](density_report.py). See [commands](../realtime/README.md).
- **Local checks** — run `.venv/bin/python -m unittest discover` and `./demo.command check`. The latter runs scripted actions in Studio without a model.

[Measurement index](../results/README.md) · [Earlier Qwen, STT and MiniCPM experiments](https://github.com/GrandeVx/qwendive/tree/bb0c7ba4cb00f7425eaa33ad1d198784f12397e8/lab)
