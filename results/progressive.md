# Incremental audio and language prefill on GB10 · 16 December 2026

[Reproduction](../realtime/README.md#progressive-audio-and-language-prefill) · [Measurements](progressive.json)

## Frontend parity

Two synthetic, 60-second inputs were processed in 100 ms steps using the checkpoint processor and the incremental implementation. Both included the normalization transition near five seconds and four rolling window shifts. The speech input produced identical emitted features. Sparse impulses and quiet noise gave a maximum absolute error of 1.20e-7. The streaming metadata matched on all 1,200 calls.

After 20 seconds of speech the median time per processor call fell from 2.40 ms to 0.19 ms. The corresponding 95th percentiles were 4.17 and 0.96 ms. This includes sample handling and CPU mel extraction. It excludes the neural encoder. The FFT and filter implementation is unchanged. The cache keeps pre-threshold features, revisits right padding and corrects the left edge on slides. Copying, finding the peak and applying the floor still touch the bounded window.

## Moving screen

Each run used a 16-second synthetic Mac microphone stream, 80 distinct customer-list frames offered at 5 Hz, SSH, the Spark and the actual desktop controller. Neither display capture nor the physical microphone was enabled. Caption time starts at the end of the last 20 ms packet above the energy threshold and ends at the Python UI event. It excludes display rendering. Panel delays are measured from individual packet boundaries and are not directly comparable between 100 and 500 ms packets.

| Mode | Frames processed | Audio tokens | First caption | Follow-up |
|---|---:|---:|---:|---:|
| Split | 74 | 160 | Lily Adams · 3,224 ms | Nora Scott · 1,745 ms |
| Progressive with early decisions | 65 | 160 | Lily Adams · 2,483 ms | Missing |
| Progressive with aligned decisions | 72 | 160 | Lily Adams · 4,302 ms | Nora Scott · 1,918 ms |

The first unpaced prototype accrued 3.8 seconds of lag and failed to finish. With bounded deferral the aligned variant acknowledged 160 packets, deferred 76 provisional writes and closed 32 units. It reused a prefix directly once. The image must precede audio in Venus history. When the prefix changes or trailing tokens are pending, the writer rebuilds the open unit. The early variant generated a long unsolicited continuation that the Mac suppressed when new speech began. Its 95th percentile packet delay reached 2,168 ms, compared with 511 ms for aligned decisions. The network, visual contention and model output varied between runs. This small sample does not isolate a causal effect of decision cadence.

## Continuous conversation

We compared one minute of identical English PCM and synthetic screens in two sessions with eight spoken requests and one quiet check. A serial probe waits for each reply before sending more data. The real-time probe keeps delivering 20 ms samples even during decoding, resends the displayed list with a changing counter once per second and checks the captions that reached the desktop controller. The eight checks require the target names in order with no other fixture name and one fresh end marker. They allow extra words. The quiet check requires silence and no fresh end marker. Latency can include an incomplete or wrong first fragment. Programmatic input contains no real screen or microphone data.

Progressive with aligned decisions scored 9/9 serially, compared with 8/9 for early decisions. In real time the aligned profile delivered all 600 tokens. It wrote 330 updates directly onto the existing provisional prefix, deferred 147, and passed 7/9 checks. A late Lily Adams was suppressed when new speech began. The recall answer announced a repetition but did not give the requested name. The list answer also added unrequested words and still passed. A serial score overstates what a user sees.

Split passed 8/9 in real time, missing recall. Both profiles processed all 60 images. Six spoken turns passed in both. The median time to the first caption on those six was 1,362 ms for Split and 1,454 ms for Progressive. Each was faster on three turns. These are medians of first visible fragments within the common successful subset. They exclude failures and do not establish a performance advantage.

The Mac profile keeps the aligned decision schedule. Early decisions remain available from the CLI as progressive-early. These settings are experimental. A lower mel time alone does not ensure a lower response time. The next controlled comparison should bound generation work per turn and measure whether an interrupted decode can yield promptly, while retaining the same screens, audio and reply checks.
