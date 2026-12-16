# Local streaming speech · 15 December 2026

[Event traces and observed filters](voice-traces.json) · [Runner](../lab/live_voice.py) · [Setup](../mac/README.md#local-streaming-speech)

An Italian Vosk model on the Mac consumed synthetic mono audio in real time. Qwen4-35B-A3B-NVFP4 on the Spark received transcript updates and 1120×740 screenshots of the local WebKit ledger, seed 73. Partial predictions could never click. Final turns used the named-target protocol with memory and completion-first instructions. The microphone was not opened.

| Trial | First partial | Final transcript | Observed outcome |
| --- | ---: | ---: | --- |
| Single request | 522 ms | 2194 ms | Scaduta, 12 matches, F at 4878 ms |
| Mid-sentence correction | 509 ms | 4707 ms | Scaduta, 12 matches, F at 8836 ms after an extra click |
| Second utterance | 524 ms | 3053 and 6414 ms | First turn interrupted, Pagata, 12 matches, B at 9080 ms |
| Built-in demo | 514 ms | 3056 and 6409 ms | First turn interrupted, Pagata, 12 matches, B at 7986 ms |

No trial changed any invoice. B means blocked. The two interruption trials achieved the requested filter but failed the model completion check. The extra click in the correction trial reopened the status menu. The persisted filter alone does not establish a clean finish.

The first two clips ended without trailing silence and forced a final transcript at EOF. The interruption trials used 1.3 seconds of silence after each sentence to exercise real endpoint detection. In both, new activity was detected at 3523 ms. The outstanding response was discarded at 3604 and 3614 ms, respectively. These 81 and 91 ms intervals measure detection to rejection of an in-flight reply, not speech onset to detection. They depend on the remaining request time and cache state. An accepted click cannot be retracted. No latency claim is made for a real microphone.

For the reproducible interruption test run `.venv/bin/python -m lab.live_voice --demo`. For the single request, synthesize “Mostrami solo le fatture scadute.” with Alice at rate 160. For the correction use “Mostrami le fatture pagate, anzi, mostrami solo le fatture scadute.” at rate 155. Feed the resulting PCM16 WAV via `--wav`. No app data or expected answer is passed to the model.
