# Duplex timing on GB10 · 16 December 2026

[Reproduction commands](../realtime/README.md#duplex-timing-experiment) · [Measurements and synthetic responses](duplex.json)

The optional **Duplex 500 ms · beta** profile uses BF16. The original conversation profile remains the default. The Mac can react locally to a new acoustic onset while GPU inference is in progress. This does not cancel running kernels. Vision and audio are still committed together. Each model packet carries the most recent image at the end of the audio interval or a reference to its predecessor.

## Same-media comparison

The Mac sent 60 seconds of English speech and silence in two contexts, with eight spoken tasks and one silence check. The same source recordings and one distinct image per second were used for all three profiles, with idle suppression off. There were 600 audio tokens in each replay. The 500 and 200 ms profiles also change the listening policy, so this measures the complete profiles. Each was run once. No user media was collected.

| Block | Checks passed | Median round trip | Above budget | Projected queue p95 |
|---|---:|---:|---:|---:|
| 1,000 ms | 9/9 | 294 ms | 0/60 | 0 ms |
| 500 ms | 8/9 | 284 ms | 10/120 | 221 ms |
| 200 ms | 8/9 | 210 ms | 210/300 | 8,994 ms |

Round trips include SSH. Queue projections add each measured round trip and subtract the arrival interval, floored at zero and reset between sessions. An unbounded projection illustrates overload. The live client ends the session at queue overflow. The alternate experimental engine was loading during the latter part of the 200 ms run. Treat the timings as exploratory.

Scoring requires the requested full names in order, no other known names, and a single end marker per spoken turn. Extra prose and repeated target names can pass. At 500 ms the model echoed part of the prompt after Simon Page and missed the subsequent recall. At 200 ms it repeated Lily Adams and missed a correction. For the seven spoken tasks passing at both 500 and 1,000 ms, the projected first text was earlier in five cases. The median paired gain was 81 ms, ranging from a 3,498 ms loss to a 993 ms gain. This does not reproduce the earlier 735 ms estimate for ungated inference. The profiles, task selection and timing boundaries differ.

In a separate 200 ms test with a changing image every block, all 95 packets exceeded 200 ms. Both target names appeared with unwanted additional text. This profile stays out of the desktop menu.

## Continuity and interruptions

The 500 ms adaptive replay answered eight questions with long silences correctly. Of 232 half-second packets, 162 were acknowledged without inference. In a separate 16-second real-time test, the desktop controller received simulated microphone callbacks every 20 ms and synthetic screen updates every 200 ms. It completed all 32 blocks, returned both expected names and had a median 291 ms delay from end of block to result. The maximum measured queue wait was 201 ms. This bypasses actual hardware capture and panel rendering.

The interruption scenario changes the list after the first fragment and asks for the last name on the new list.

- With no inserted silence, the default profile finished the old list and ignored the new request. Duplex interrupted at the next block and returned David Day.
- With a 500 ms lead-in, Duplex emitted another old-list fragment before the correction began and then returned David Day. The strict screen-switch test failed.
- With a wall-clock synthetic stream and an immediate correction after receiving the first caption, the Mac detected activity 58 ms after switching input. It suppressed a late 16-character fragment. The server acknowledged the interruption about 1.06 seconds after switching. The new response listed three surnames instead of the requested full name. The first caption in this test arrived after a different number of blocks than in the replay above. The screen was static within each list, and input continued during inference.

A successful client interruption cannot guarantee that Venus follows the new request. Old tokens already in KV remain visible. Exact image reuse saves encoder work but each accepted block still consumes visual context. Lowering the interval therefore also shortens the visible history in seconds.

## Earlier generation trial

A separate offline GPU container used the same 120 half-second inputs with a relaxed rule. It forced listening only on interruption or when no answer was pending, allowing Venus to speak during ongoing user speech. All nine checks passed, including recall. Four responses echoed instructions such as “Just the name”. Fifteen blocks exceeded the period even before network overhead. These timings exclude SSH. The relaxed rule has no timed interruption validation and is not enabled in the desktop profile.
