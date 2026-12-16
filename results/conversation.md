# Conversational MiniCPM-o on the Spark

15 December 2026 · [Full traces](conversation.json) · [Client](../lab/conversation_check.py) · [GPU implementation](../omni/conversation.py)

**No complete filtering task passed in eight trials.** On the original 1120×740 screen, the text instruction “Mostrami solo le fatture scadute” elicited `C 600 200`. It opened the correct menu. After seeing the new screenshot, MiniCPM-o returned `F` with that menu still open and all 36 invoices still present. The spoken instruction elicited `F` immediately. An incorrect one-token answer can make latency look good.

## Reproduce

Use the [Spark setup](../omni/README.md), including the new conversation module. From the project root on the Mac, use a new output directory. Omit `--clips-from` to synthesize every clip locally with Alice. A previous native suite supplies the seven original WAVs when available. Additional commands are synthesized afresh.

```sh
.venv/bin/python -m lab.conversation_check --suite --clips-from results/web/omni-native --output results/web/chat-run
.venv/bin/python -m lab.conversation_check --mic --seconds 30
```

The second command and [Finder launcher](../mac/omni-chat.command) explicitly activate microphone capture after loading. They send speech and the fictional WebKit viewport to the Spark over SSH. They allow clicks within that fixture only. Use fictional data. Wait for “Microfono attivo”. Ctrl-C stops the session. A cold load took roughly two minutes. Live input is not written to WAV. Outputs and the fictional ledger state are logged. The measured trials used synthesized speech only.

## Method

One pinned MiniCPM-o 4.5 on NVIDIA GB10 with the existing Qwen service running. The worker uses the model's native chat template, processor, audio and image encoders and greedy language-model decoding, with thinking and speech output disabled. The lower-level implementation keeps the text response format consistent across modalities and exposes KV reuse. The model sees user input, full screenshots and committed replies. No OCR, DOM, task targets or transcripts are supplied in audio trials. Evaluation reads ledger snapshots separately. Commands use the same normalized coordinate system as the earlier [duplex baseline](omni.md).

Most trials restrict output to `C x y`, `W`, `B` or `F`. Only complete replies can produce clicks. The Mac checks for identical screen pixels before execution and blocks a repeated click at the same pixel on a previously seen screen within a turn. Consecutive clicks get a fresh screenshot. A click limit of six per turn bounds loops. The worker caps the prompt at 16,000 tokens. History belongs to the current session and is discarded on reset or exit.

### A–B · First click on matched screens

Two layouts, seeds 73 and 97. The alternate fixture rearranges filters, option order, rows and columns. For the overdue task a first-click hit means opening the status menu. The screen contents are identical across the two input modalities for each layout.

| Maximum slices | Actual visual tokens | Text hits | Audio hits |
|---:|---:|---:|---:|
| 1 | 64 | 0/2 | 0/2 |
| 4 | 320 | 0/2 | 0/2 |
| 9 | 448 | 1/2 | 0/2 |

The remaining tests used nine as the maximum. At that setting an unconstrained diagnostic also produced the same first action on both layouts for each modality. On separate explicit requests to open “Stato”, “Cliente” and “Mese emissione”, text opened the requested menu in 3/6 cases and audio in 0/6. These are first-click probes. They do not measure completion.

### C–D · Updated screens and persistent history

The complete tasks were overdue invoices and overdue March invoices, each on both layouts with both modalities. Text passed 0/4 and audio passed 0/4. Seven trials stopped with a premature `F` and one hit the repeat guard. A pass requires the correct filters, matching records, no pending menu or editor, no unexpected write, a completion claim and correct state after reload. These trials share initial conditions with the first-click probes.

In each seven-turn audio conversation, the user requested unpaid March invoices, corrected the status to paid, narrowed to Verde Officina, requested descending amount order, requested the second invoice, changed their mind and requested a reset. Neither layout reached the requested filtered view. The ordinary layout retained 12 frames and 134 audio tokens by the last inference. Repeating the first three turns while retaining only the latest two frames and all prior audio and actions also failed. The intended subset contains only one invoice, so the “second” request could have tested abstention. The prerequisite view was never reached. Both attempted resets left a menu open. The ledger audit remained empty.

### E · Interruption and cumulative speech

One prediction runs at a time. The newest unsent cumulative audio replaces older previews. Only complete turns after 600 ms of quiet can act. A peak threshold of 800 in signed PCM16 at 100 ms intervals detects activity. Previews never enter history. A newer utterance revokes pending actions locally. GPU work already in progress runs to completion.

Five paced replays tested corrections with 200, 550 and 1450 ms gaps and cancellation with 550 and 1450 ms gaps. The two 550 ms replays had a new onset during the preceding final prediction. Both obsolete replies were discarded. Both were `F`. An offline test separately verifies revocation of a simulated click. Both cancellations ended in `W` with no click. All three corrections failed to apply paid status and March together. These two cancellations alone cannot establish general interruption accuracy.

### F · Cache controls

Medians in milliseconds over three repetitions per condition. Each repetition resets the session, queries the original screen twice then changes to the alternate screen. Cache modes rotate. The times include encoding, SSH, processing and decoding, excluding screenshot capture, model loading and action execution. The replay does not execute clicks.

| Input and screen | No reuse | Visual embeddings | Visual and KV |
|---|---:|---:|---:|
| Audio, same | 1274 | 388 | 298 |
| Audio, changed | 1287 | 1282 | 1257 |
| Text, same | 1946 | 1049 | 954 |
| Text, changed | 1948 | 1941 | 1924 |

Repeated audio yielded a wrong `F`. Repeated text yielded the correctly located first click. The changed text screen yielded a miss. All three cache modes agreed on the outputs. The KV cache checks the actual multimodal embedding prefix and crops before reusing it. The original screenshot reused 637 tokens for audio and 620 for text. Changing the screenshot left only 138 reusable tokens. Image embeddings are keyed by RGB content, dimensions and slice limit. The current implementation re-encodes cumulative audio and reconstructs the prompt each time. This is a conservative cache experiment.

One voice, two layouts and a small set of commands cannot establish general capability. The full task and control tests ran in stages with one resident worker. The consolidated suite and microphone entry point are provided for replay. Qwen remained available, and the temporary MiniCPM-o container was closed after testing.
