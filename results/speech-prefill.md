# Incremental speech prefill

15 December 2026 · Qwen4-35B-A3B-NVFP4 · GB10 · installed HyperFlare on loopback 8894

## What is incremental

Hex still transcribes growing audio clips on the Mac. The Spark receives the complete latest text so Parakeet can revise any word. With `--incremental`, the [session worker](../lab/spark_session.py) puts the words before the provisional flag and time. The same words can then match across revisions and finalization.

After returning a provisional decision, the worker uses idle time to continue the user message up to the words, leaving mutable trailing punctuation outside the checkpoint. It discards the one generated token. A new request, cancellation or acceptance supersedes that work. Only an acknowledged decision enters memory. The engine can use an earlier matching token prefix when the speaker or recognizer changes direction. The worker never splices guesses together. Eviction, revised words, a changed screen and new history can all shorten the match.

## Controlled probe

[Raw requests](speech-cache.json) · [13 partials and one final](../fixtures/speech-revisions.json) from a synthetic Italian voice, including the revision from “Marte” to “marzo”.

The [probe](../lab/speech_check.py) ran serially on the Spark, replaying text without audio pacing. Both arms used the same incremental message layout, one image preparation per series and a grammar forcing W. Four pairs used four synthetic 1120 × 740 images, alternating arm order with disjoint session tags. Each call required one admission, one completion and no cancellations or failures. Times include local HTTP and decoding. They exclude transport from the Mac, speech recognition and metrics reads.

| Across four series | Image only | Image and speech |
| --- | ---: | ---: |
| Decision requests | 56 | 56 |
| Additional speech preparations | 0 | 52 |
| Decisions reusing tokens past image preparation | 0 | 48 |
| Uncached decision tokens | 2,264 | 1,652 |
| Uncached tokens in speech preparation | 0 | 292 |
| Median time for one W | 83 ms | 82.5 ms |
| Sum of decision times | 4,726 ms | 4,638 ms |
| Sum of speech preparation times | 0 ms | 2,276 ms |
| Sum including image and speech preparation | 6,179 ms | 8,383 ms |

Both arms launched vision once per series. All eight replacement images triggered vision again and are excluded from the sums. The speech arm reused up to 21 extra tokens relative to the image preparation. Counts include shared JSON formatting. The 0.5 ms median difference is too small to establish a latency benefit. The serial total rose 36%. In live operation some work overlaps pauses, so the serial increase is not a measure of user-perceived delay.

## End-to-end replay

The [replays](speech-replays.json) used synthetic WAVs with real Hex, Qwen and a fictional WebKit ledger. Free actions used early clicks and 480 ms previews. With three retained images, both the default and incremental clients passed the 2,400 and 6,500 ms correction pauses. At 200 ms both received the entire instruction including March, selected only Pagata and incorrectly declared completion with 12 results. No records changed. These runs differ in message layout and timing and share the installed server cache.

Two additional incremental replays of a longer instruction with six retained images both selected March 2026 and Pagata, stopped with F and showed four results after reload. The first clicks came 400 and 408 ms after the final transcript. Neither replay made an early click. These small samples do not establish an accuracy improvement.

## Native text checkpoint

The [native patch](../patches/hyperflare-text-checkpoint.patch) adds `chat_template_kwargs.cache_text_prefix_bytes` to a separate copy of the deployed HyperFlare source at f705086b, including the existing scheduler changes. It uses the tokenizer's original offsets to choose the last complete token boundary at or before the requested UTF-8 byte count in the final text part. The decision request itself saves the checkpoint. Final transcripts do not request another text checkpoint. The image prefill at speech onset stays enabled.

The release build and four targeted Rust tests passed. A live probe rejected a cut inside the accented character in “Città” with HTTP 400 and reused the correctly encoded prefix on the next extension. All three arms used this same binary and the installed Qwen weights on loopback 18894 with one concurrent request, a 43G memory limit and zero host prefix memory. The image patch was absent. The deployed service continued on 8894.

### Fixed output on the isolated server

The [measurements](native-text.json) include six rotated series per arm followed by three diagnostic series per arm with graph counters. The following table covers the first six only. The prompt layout, grammar, checks and timing scope match the controlled probe above. Each series starts with an image preparation and ends with a separate replacement image check.

| Six series per arm | Image only | Extra request | Native text |
| --- | ---: | ---: | ---: |
| Decisions | 84 | 84 | 84 |
| Additional speech requests | 0 | 78 | 0 |
| Decisions reusing tokens beyond image preparation | 0 | 72 | 72 |
| Uncached decision tokens | 3,396 | 2,478 | 2,478 |
| Median decision time | 94 ms | 90.5 ms | 127 ms |
| 95th percentile, nearest rank | 99 ms | 96 ms | 142 ms |
| Sum of decision times | 7,825 ms | 7,611 ms | 10,725 ms |
| Sum including image and speech preparations | 10,245 ms | 13,848 ms | 13,259 ms |

Both text arms matched on prompt and cached token counts for every decision. Native text eliminated 78 HTTP calls and lowered serial time 4.3% versus the extra request. It raised serial time 29.4% versus image only and moved work onto the decision path. The default remains image only.

The diagnostic rerun repeated the first three seeds with fresh session tags. Each of the 39 native partials launched two prefill graphs and three snapshot graphs. Each image-only partial launched one prefill and two snapshots. Extra-request mode paid the second prefill and third snapshot in a separate call. Each final used one prefill and two snapshots. The counters identify the split but do not measure time inside each graph. All 27 series across both runs launched vision once before the replacement, and all 27 replacement frames triggered fresh vision.

### Free actions with synthetic speech

The [isolated replays](native-text-replays.json) used the same two text modes, 480 ms previews, early clicks and the same synthetic WAVs. The correction tests retained three images. Both modes passed at 2,400 and 6,500 ms. At 200 ms both reported F with Pagata selected but March missing, leaving 12 results instead of four.

The longer instruction retained six images. We ran extra, native, native, extra in that order. Both native runs clicked 411–415 ms after the final transcript and returned the four expected results. Extra mode opened a menu about 3.9 seconds before finalization in both runs. It dropped Pagata once and passed once. The first click only opened the menu. All four final transcripts matched. No records changed in any replay. Scheduling and the shared server cache can affect these small samples, so they cannot establish an accuracy ranking.

The temporary service was stopped after testing. The original process on 8894 stayed active with the same PID. We retained the isolated executable and removed its build intermediates.

## Reproduce

On the Mac, from this checkout, using the existing synthetic clips or omitting `--clips-from` to synthesize them again. Choose a fresh output directory for each run. Remove `--incremental` for the default client.

```sh
.venv/bin/python -m lab.continuous_check --early --incremental --images 3 \
  --clips-from ../qwendive/results/web/omni-native --output results/web/speech-test
```

On a quiet Spark with Pillow and the project files, run `python3 -m lab.speech_check --trials 4 --output speech.json` for the two stock modes. The three-arm probe requires the text-patched binary running separately on loopback 18894. Run `python3 -m lab.speech_check --native-text --seed 120666047 --trials 6 --output native.json` there. The current probe also records graph counters. Use fresh output filenames.

For Mac replays against that same isolated server, replace `--incremental` in the Mac command with `--native-text` or `--isolated --incremental`. The older `--native` option targets a different binary with the image patch. No command starts an inference server.
