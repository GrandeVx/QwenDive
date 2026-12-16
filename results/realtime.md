# QwenDive live session research · 16 December 2026

The original microphone session kept no trace. This reproduction uses raw synthetic English speech and two fictional tables. It tests a failure mode matching the reported symptom. It cannot establish the exact cause of the earlier microphone session.

## Experiment

A single Realtime-Venus-Omni worker on GB10 receives one image and 16 kHz audio per second of replay. A session contains four spoken questions about two customer lists, then repeats the sequence without resetting context. The same voice (Samantha, 160 words per minute), generic conversation prompt, 880 × 560 layout, blank intervals, greedy decoding and model revision are used in each condition. Each synthetic utterance has 0.5 s of leading silence, six seconds of trailing silence and padding to a full block. Six more seconds precede every turn after the first. The replay advances as soon as the server acknowledges a packet. Media time and wall-clock time differ.

The score checks for the expected full name in the model's output. Inspect [the replay](../lab/realtime_check.py) for the inputs and [the service](../realtime/service.py) for the exact rule. Quiet packets still traverse the connection. In adaptive mode the inference clock pauses after two quiet seconds when the image is identical and the model has no unfinished response. All new images are processed. No intent parser, speech recognizer or weight update was used.

## Results

Full ingestion gave one correct name and seven empty replies. Adaptive pacing gave eight correct names. Both runs received 116 one-second packets. Median round-trip time for processed packets was 735.0 ms with full ingestion and 641 ms with adaptive pacing. The latter acknowledged 73 unchanged quiet packets without a model step (median 17 ms). These times measure individual packets, not end-of-question latency. See [per-packet measurements](realtime.json).

A separate synthetic voice test using the experimental notes profile emitted a note containing “Olivia Green” for the first customer, then emitted an erase event on request. The model can also emit a note for an ordinary question in this profile. It is opt-in.

## Interpretation

Rapid back-to-back questions with a two-second tail worked in a separate four-question replay. With longer pauses, three different prompts all led to silence after the first answer under full ingestion. Packet acknowledgments continued with 10 audio and 64 image tokens on each step. This makes an inference-side failure reproducible even without microphone hardware. It does not isolate a particular cache, attention or decoding defect.

A separate run through the desktop controller delivered two synthetic questions in 100 ms pieces at real time, separated by about 11 seconds. The controller returned both correct names and the server rejected an overlapping client. The isolated WebKit demo also returned the expected first name. No real microphone or full desktop contents were used in these checks.

The speech samples and scenes are narrow. Background sound, blinking controls and cursor motion can keep the model busy. Very quiet speech can fall below the thresholds. For tasks requiring elapsed time, compare with full ingestion. Speech output and OS input automation are outside this client.
