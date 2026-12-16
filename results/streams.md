# Independent encoders on GB10 · 16 December 2026

[Replays and protocol](../realtime/README.md#independent-input-streams) · [Measurements](streams.json)

Use **Flussi separati · beta** for testing. The original conversation profile remains the default. No user microphone or desktop was captured. The wall-clock tests used the Mac controller with synthetic English audio and PNGs over SSH to the deployed Spark service. They exclude physical capture and panel rendering. Each configuration ran once.

## What changed

Vision receives changed images on a separate channel. The speech encoder accepts ordered 500 ms packets and maintains its own history. Both can work on newer input while the language decoder is busy. One writer owns language KV. Venus needs the visual prefix before the corresponding audio tokens, so the latest visual features are still represented in every language unit. During listening the known control tokens are appended in the same forward. The model still gets at most two opportunities to answer per second. Processing more visual updates does not give Venus a permanent record of transient events between those decisions.

## Desktop timing

A 16-second replay fed identical PCM at 20 ms intervals and an image of a customer list with a changing counter every 200 ms. All profiles consumed all 32 blocks, 160 audio tokens, and returned Lily Adams and Nora Scott at the same block indices (19 and 28). Timing starts at each block boundary and includes queueing and transport. The median below includes silent and listening decisions. The last two columns measure the only two visible replies in this replay.

| Profile | Median | p95 | Blocks over 500 ms | First reply | Second reply |
|---|---:|---:|---:|---:|---:|
| Duplex | 283 ms | 645 ms | 5 | 623 ms | 649 ms |
| Split | 122 ms | 535 ms | 2 | 580 ms | 535 ms |
| Speculative prefix | 124 ms | 557 ms | 4 | 589 ms | 557 ms |

The split path sent 74 of the 80 visual updates. The baseline sent 32. The speculative path sent 72, superseded three on the server and adopted only five early KV prefixes. It remains CLI-only. With unrestricted intermediate frames, the split path previously processed 68 of 80, with a 197 ms median and 864 ms p95. The final controller coalesces intermediate frames while awaiting a response. It always includes the image at the next audio boundary. These timings do not establish sustainable throughput for full desktop PNGs.

## Output quality

A pilot committed each screen as a separate vision-only turn and then sent audio-only turns. It missed all four targets on the static-list test. Restoring the native token order while keeping the encoders separate recovered all four targets. The speculative prefix profile also found all four names, with an awkward first sentence. The target checks accept extra words.

A separate serial replay with 60 seconds of changing synthetic input matched the saved Duplex run on every input digest, text fragment and end marker. Both passed eight of nine checks. The model echoed a request and then failed to recall the second name when the table disappeared. Serial median round trip changed from 284 to 193 ms. The two measurements were made at different times.

## Long pauses and interruptions

The split profile processed 232 consecutive packets (116 seconds) without dropping audio, including five KV window shifts. The expected full name appeared in seven of eight answer windows. Only six contained just the requested name. The fourth answer did not finish in its window. During the next pause the model added Henry Cole, then answered Olivia Green. In the seventh window it returned Sarah without White. Do not infer a causal link with eviction from this run. Continuous silent audio consumes more context than the adaptive duplex baseline.

Both split profiles handled a synthetic correction inserted immediately after the first response fragment in a serial replay. The harder wall-clock desktop trial started the correction upon receipt of that caption, with the microphone simulation running throughout inference. Local onset notification arrived 60 ms after the simulated input switch, and a late fragment of 16 characters was discarded. The server acknowledged the interruption after 735 ms. Venus named three surnames instead of answering David Day. Client suppression and semantic recovery should be evaluated separately.

In a reset test on the deployed service, two outstanding audio packets were associated with frame IDs 2 and 3 in order. With speculative prefill, the first packet invalidated the original candidate and the second reused its candidate. Both split profiles showed 82 then 156 context tokens. Switching back to Duplex and then to the default profile restarted sequencing and produced the expected initial context lengths.
