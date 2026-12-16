# Italian speech with Qwen4 and Parakeet v3

The Mac runs Hex 3.8.1 with the installed Parakeet TDT 0.6B v3 model in Italian, or Vosk small-it-0.22. The Spark runs Qwen4-35B-A3B through the existing tunnel. See [setup, launch and replay](../mac/README.md#parakeet-v3-with-hex). The benchmarks used synthetic audio only. No microphone, external web application or real billing data was involved.

## Transcription

[Paired results](stt.json) for the same 12 synthetic Alice clips, 55 reference words, mono 16 kHz PCM. Seven clips came from the earlier Omni run and five were synthesized for this test. Matching ignores punctuation and case.

| Recognizer | Exact utterances | Word edits | Median processing time |
| --- | ---: | ---: | ---: |
| Parakeet v3 | 12 / 12 | 0 | 211.5 ms |
| Vosk | 9 / 12 | 5 | 337.5 ms |

Timings measure processing of a complete file at full speed after one warm-up, including the Hex process and temporary WAV for Parakeet. They exclude capture, silence detection, Qwen and clicks. Vosk processes live audio incrementally. Hex reports no native streaming support for this model, so the client repeatedly decodes a growing utterance. These timings do not predict perceived latency. The synthetic voice and small vocabulary also limit generalization. Both recognizers preserved “marzo” in both reference clips containing that word.

## Interruptions and corrections

The [replay runner](../lab/voice_check.py) feeds identical WAVs at real-time speed to both listeners. It uses a fresh isolated 1120 × 740 WebKit window per run with fixture seed 73. Both listeners use session history. The model sees only the viewport and text. The runner reads the application state for scoring after the agent stops.

Say “Mostrami le fatture da pagare per marzo”, then “Anzi no, quelle pagate”. The pauses below are inserted silence between files. Short pauses can produce one final utterance. Success requires a final F, Pagata and March 2026 after reload, four results, no customer filter, no edits and no open editor or menu before reload.

A development run with a single overall visual check passed only one of six cases, despite correct final goals in all six. One false finish left only March selected. The revised check asks Qwen to inspect each requested selection separately, then confirm the overall result. These checks apply only to conversational views. They use model-generated properties and never receive fixture controls or state. The trace retains the agent's initial decision, including B if a positive recheck changed it to F.

An experimental retry for a missing selection caused unrelated clicks, including opening an editor, cancelling and clearing filters. It was removed. A failed check ends the turn without another click. An earlier click may already have changed the page. Use only the isolated test app.


## Final replay

[Raw run](parakeet-replay.json) with separate checks and no automatic retry. Each row is a single replay. The last column measures the interval from the final transcript of the correction to the last stop. It includes all subsequent actions and verifier calls. It excludes the wait for speech recognition.

| Inserted silence | Recognizer | Status after reload | Month | Last stop | Passed | Final to stop |
| ---: | --- | --- | --- | --- | --- | ---: |
| 200 ms | vosk | Pagata | 2026-03 | F | Yes | 4472 ms |
| 200 ms | parakeet | Pagata | 2026-03 | F | Yes | 7154 ms |
| 2400 ms | vosk | Pagata | 2026-03 | F | Yes | 7716 ms |
| 2400 ms | parakeet | Pagata | All | B | No | 5413 ms |
| 6500 ms | vosk | Pagata | 2026-03 | F | Yes | 4357 ms |
| 6500 ms | parakeet | Da pagare | 2026-03 | B | No | 2437 ms |

All six final goals contained both requested conditions. At 2.4 s Parakeet's run opened the month menu and proposed F without selecting March. The separate check rejected it. At 6.5 s the proposed click for Pagata left Da pagare selected. No run edited an invoice. Vosk's 200 ms run needed the independent check to resolve an initial B on a correct screen.

These are development cases, reused while refining the checks. The two listeners finalize at different times, so the first task can be interrupted on different screens. For example, at 6.5 s the first turn was interrupted with Vosk and already complete with Parakeet. Three trials per listener cannot establish an end-to-end ranking. The next comparison should replay identical final text from fixed intermediate screenshots to isolate visual action errors, then repeat with natural Italian speech.
