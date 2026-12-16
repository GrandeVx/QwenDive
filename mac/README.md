# Mac client

Follow [setup](../docs/setup.md) first. Use [native-sync.command](native-sync.command) or run `./demo.command sync` from the repository root. Choose a display, then press **Condividi e parla**. The client sends microphone audio and images of that display to your configured Spark.

**Conversazione · 1 s** is read-only. In control mode, review each proposed click or field edit before approving it. Positioning is experimental. Use a disposable workspace.

[desktop.swift](desktop.swift) handles capture, the panel and local input. [desktop.py](../desktop.py) coordinates the session. [web_fixture.swift](web_fixture.swift) hosts the isolated [Studio](../fixtures/studio/index.html) used by `./demo.command check`.

[Reference runtime](../realtime/README.md) · [Native profiles](../native/README.md) · [Measured limitations](../results/README.md)
