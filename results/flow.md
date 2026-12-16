# Interruptible multimodal inference on GB10

## Design and test plan

The pinned model reads a causal sequence. Its explicit unit contains an image before speech, then either listening markers or generated tokens. In the previous motion test 73 of 160 updates rebuilt a provisional prefix, with one direct append. The prior GPU profile attributed 531 ms of a 603 ms block to matrix multiplications. CUDA Graphs only address dispatch overhead. Reducing redundant forwards and measuring the time to the first visible text take priority over counting graph launches.

**One owner of language history.** The socket reader sees every 20 ms packet, including packets arriving while generation runs. Detect new speech there using the existing three-frame onset rule. Attach the current onset revision to each 100 ms boundary. Check for a newer revision before and after each native sample and before committing the unit. A running kernel must finish. The writer can discard only the current unpublished response. Save the post-input cache cursor, repetition buffers and response counters. On cancellation rewind to that cursor and commit a listening unit. Previous published turns remain intact. Acoustic onset is a timing signal. It can fire on unrelated speech.

**Independent image lifetime.** Keep a bounded, session-local cache of image encoder outputs and one replaceable observation. Allow audio encoding to advance while a newer image is pending. Pin the latest eligible observation on each fifth audio token. Later images cannot leak backwards. Hold speculative language writes while the image is changing. Append only missing speech if the visual prefix survives. Otherwise replay the open unit once at the decision boundary. This preserves the checkpoint's multimodal order. An independent learned cross-attention memory would require a model change. A brief image between decisions can be lost.

**CUDA.** Record the common BF16 shapes on fixed-address FlashAttention KV before the encoder threads start. Replay only those shapes with a device-side position. Cold capture, replays, ungraphed shapes and end-to-end delay must be distinguished. Match a reference with cache relocation and multiple positions. Retain the eager path if graphs cost more.

**Controls.** Compare legacy progressive, token cancellation alone, independent vision with cancellation, and its graph variant. Keep the 500 ms decision cadence, 100 ms acoustic encoder, weights and prompt fixed. Use only synthetic media. Check the real-time Mac controller, cancellation during a live forward, state after reset, ordering under load, and the previous 60-second conversation. Track missing and stale captions as well as successful response times. No automated desktop actions.

## Motion and CUDA

The 16-second replay offers 80 synthetic images, changing a clock five times per second while two questions play. The Mac timestamps captions before rendering. Elapsed time sums use per-packet counters, rounded to milliseconds. The prefill counter includes KV bookkeeping and control tokens, and may include contention from overlapping GPU streams. It does not measure isolated kernel time.

| Profile | Total prefill | Open-unit rewrites | Median decision delay | First name | Second name |
|---|---:|---:|---:|---:|---:|
| Progressive | 11.52 s | 73 | 190 ms | 4,288 ms | 2,004 ms |
| Preemption alone | 11.91 s | 76 | 195 ms | 4,301 ms | 1,926 ms |
| Flow | 5.46 s | 11 | 189 ms | 4,198 ms | 1,938 ms |
| Flow with graphs | 5.74 s | 12 | 182 ms | 4,198 ms | 1,897 ms |

Progressive and interruption-only were recorded before adding the stale queue guard. Neither encountered a cancelled decode in the motion trial. The two Flow profiles were rerun with the guard. All four paths returned Lily Adams and Nora Scott, acknowledged 160 audio tokens and closed 32 units. Decision delay starts at the last input packet of a unit. Caption delays start at the last voiced sample block in the corresponding question. Flow selected 32 observations for the writer. Its vision encoder may still process additional frames. It deferred 117 writes, so many speech tokens were encoded early and incorporated into language history later. The gain comes from doing fewer speculative writes. It does not establish a twofold conversational speedup.

An A/B/A image sequence hit the exact-image cache on the third observation. After three silent units all profiles retained 230 positions including the eight-token prefix, and fresh sessions restarted with the same initial length. The small GPU reference check compared logits after rewinding to two positions and relocating KV. The graph variant replayed 65 forwards on the motion test and took 1,250 ms for pre-capture. Differences between the two runs are too small to justify enabling it in the desktop panel. Use the eager Flow variant there.

## Interrupted generation

The probe locates the first answering block with the question about the first name, resets, then starts the same input again. On the chosen block it waits 200 ms, changes the list and sends the correction from its first voiced frames. Most other packets are serial. This is a targeted cancellation experiment, separate from the real-time conversation replay.

On block 50 the older worker finished Lily Adams and the client waited a further 317 ms after sending the correction's first 100 ms. Flow rolled back two generated positions and returned no obsolete text. It observed cancellation 38.93 ms after the Spark's energy detector fired, then completed the listening commit at 143.76 ms from detection. The client waited another 104 ms after the same 100 ms of correction input. The three clocks start at different points. Detection itself requires three consecutive 20 ms frames, plus transport. No guarantee can be inferred from a single interruption.

The follow-up asked for only the last customer. Flow returned Emma Stone and David Day, failing the single-name check. Progressive returned David Day but two end markers during the correction window. Stopping computation and understanding the new request are separate requirements.


## Conversation under load

An early run logged repeated attempts to cancel already obsolete queued units. The revised writer now checks the onset revision before projecting logits, marks a superseded boundary as listening and waits for the later PCM to rearm the gate. The final replay skipped ten obsolete boundaries and interrupted four in-flight attempts. The longest observed delay to the cancellation check was 146 ms. Unlike the controlled interruption, these include natural pauses and scheduling contention. A 20 ms packet interval does not guarantee response within 20 ms.

Each profile ran in real time on the Mac through SSH to an isolated local Venus worker. Each consumed 600 acoustic tokens from 60 seconds of English speech and silence in two sessions, with a different synthetic image each second. The scoring rule requires expected names, no distractor names, and a fresh turn end. The silent interval checks for no caption or end marker. It allows unrelated words and is sensitive to missing spaces. One control run interrupted by a second worker startup was excluded.

Flow scored 5/9. It gave the correct first and last names without a fresh end marker. It ran together “John West” and appended an unsolicited question on the list task. On recall it promised to repeat the name but did not give it. The aligned 500 ms decision clock remains. A revised scheduling policy should be judged by visible responses and turn quality in addition to prefill work.

The repeated Progressive control scored 4/9, with no visible text in the first two turns. In the previous [progressive study](progressive.md) it had scored 7/9. The one-check difference here is smaller than the variation between runs. Flow reduced provisional rewrites from 73 to 3 in this one-image-per-second test. The 95th percentile acknowledgement delay stayed near 1.09 seconds in both modes. Keep the new path opt-in. The next controlled study should bound output work between turns and measure both missed end markers and the rate of unintended interruptions.

[Measurement data](flow.json) · [Reproduction commands](../realtime/README.md#token-interruption-and-separate-visual-memory)
