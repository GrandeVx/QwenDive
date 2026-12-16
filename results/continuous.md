# Continuous Qwen session on GB10

[Recorded results](continuous.json) · [Mac setup and reproduction](../mac/README.md#continuous-spark-session) · [Runner](../lab/continuous_check.py)

15 December 2026. Parakeet v3 via Hex on the Mac. Qwen4-35B-A3B-NVFP4 on the existing HyperFlare service, thinking disabled, top-k 1. All speech was synthesized with Alice. Only the local invoice fixture in WebKit (1120 × 740, seed 73) received clicks. No microphone, personal desktop, or real account was involved.

## Session boundary

The [Mac controller](../lab/continuous.py) streams changing screenshots and speech over one SSH connection. The [temporary Spark process](../lab/spark_session.py) keeps accepted chat turns and recent images. Older image turns keep their text. The model sees raw Italian utterances and timestamps. It receives no task decomposition, UI metadata or expected results. Only the test runner reads the fixture state after execution. Pending and rejected proposals do not enter accepted history.

The receiver can replace a pending request and shut down the previous HTTP connection while decoding. Cancellation counts indicate client attempts. We did not measure when GPU work stopped. Each inference uses a separate HTTP call to the existing HyperFlare API. Incoming tokens cannot be inserted into an already running forward pass. The server decides prefix reuse. Cached-token counts include text, can reflect other trials, and do not imply a permanently allocated KV cache. Images are sent over SSH only when pixels or viewport change, then included in full when the Spark worker constructs its local prompt. No engine build or service change.

## Correcting an instruction

The same two audio clips from the earlier [Parakeet trial](parakeet.md) were used with 200, 2400 and 6500 ms of inserted silence. “Mostrami le fatture da pagare per marzo” followed by “Anzi no, quelle pagate.” One trial per cell with 480 ms partial transcription cadence, rotating the order of the window sizes. All conditions keep text history. Success requires F, Pagata, March 2026 and four matching rows after reload, empty query and customer, no writes, and no open menu or editor before reload.

| Images including current | 200 ms | 2400 ms | 6500 ms | Peak cached tokens |
| ---: | --- | --- | --- | ---: |
| 1 | F without March | Pass | F without status | 413 |
| 3 | F without March | Pass | Pass | 2,027 |
| 6 | January, step limit | Pass | Pass | 4,468 |

Five of nine passed. The 200 ms pause produced one correctly transcribed sentence in all three trials. Three false F decisions across the matrix show why the agent's verdict and state score are separate. At 2400 ms all three trials interrupted the first plan. Five exact partial proposals across the matrix could be reused on finalization after rechecking the viewport and pixels. Their clicks arrived 25–62 ms after the final transcript. This interval excludes speech recognition and preceding inference. The controller logged 22 cancellation attempts and five stale responses. Logged clicks matched the current revision and decision ID. These observations cannot rule out every race.

In a second three-image run with early clicks enabled the same two pause lengths passed. No pair of successive partial proposals qualified for early execution on those short clips. The retries, cache state and timings vary. This small, reused fixture is unsuitable for ranking configurations or estimating general accuracy.

## Action before speech ends

The [longer sentence](../mac/README.md#continuous-spark-session) used a 7.229 s WAV and a six-image window with early execution enabled. A single unconfirmed prediction in a development test clicked an unrelated control and opened an editor. The retained version requires two successive partial transcripts with matching target label, unchanged viewport and pixels, and coordinates within 1% on each axis. This is a timing guard, not a check of the target's meaning.

| Partial cadence | First click | Final transcript | Last stop | Ledger |
| ---: | ---: | ---: | --- | --- |
| 480 ms | 8,163 ms | 7,523 ms | F | Correct |
| 800 ms | 4,283 ms | 7,572 ms | Step limit | Correct |
| 960 ms | 6,728 ms | 7,767 ms | F | Correct |

Times start at session creation. The last 40 ms block above RMS 400 ended at 6,960 ms in the WAV. Audio energy around both early clicks exceeded that threshold. Both clicks targeted the month menu. The 800 ms run waited repeatedly and exhausted ten decisions on the last click. One run per cadence is evidence of feasibility only. No scored replay changed an invoice. Live speech, unrelated applications and sustained sessions remain untested.
