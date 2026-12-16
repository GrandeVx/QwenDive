# Abstention and native-resolution crops

Tested on 15 December 2026 using the existing Mac tunnel and [Qwen4-35B-A3B-NVFP4 on HyperFlare](spark.md). The service, weights and decoding recipe stayed in place. All pointing tests used the virtual overlay on the test window. No system input was generated.

## Can one token certify a click?

**Keep the score filter offline.** The model often confirms a correctly spelled button anywhere in a crop, even when the proposed center misses it. Confidence alone did not reliably separate those errors from good points.

[Full summary](precision-summary.json) · [Run counters](precision-run.txt) · [Generator](../lab/precision.py) · [Analysis](../lab/calibrate.py)

```sh
.venv/bin/python -m lab.precision --seed 572979 --output results/precision.jsonl
.venv/bin/python -m lab.calibrate results/precision.jsonl
```

The first command requires a new output file. Use another filename to repeat the run. With an existing file, `--resume` checks every saved case and continues from the first missing one. For fresh timings use a different seed. This run used Pillow on the Mac with Arial, Arial Bold, Verdana and Pillow's built-in font. The renderer varies theme, requested label, text size, position, button outline, color and corner radius. It uses a different order number for every image.

The run contained 1,000 distinct 320×160 synthetic crops, half positive in each split. All case IDs and image hashes were checked against regenerated samples. The 400 calibration cases and 600 held-out cases use the same generator and eight requested labels. This split tests fresh renderings within that distribution. It does not test entirely new applications or unseen vocabulary.

All requests used the ordinary unanchored center prompt, one output token, thinking off, top-k 1 and a grammar allowing C, W or ?. HyperFlare returned log probabilities for literal C (34), W (54) and ? (30). A preliminary request that forced ? still reported the same three scores as the unconstrained request for the same image. We used the endpoint's full-vocabulary log probabilities, with no direct read of model tensors.

The conditional score is the probability of C divided by the combined probability of C, W and ?. The margin subtracts the larger conditional alternative from that score. The combined probability measures how much of the original distribution the grammar retains. This can be small when the tokenizer favors space-prefixed answers. On 172 of the 600 held-out cases the three literal tokens accounted for less than 10% of the probability mass. The model never emitted ? in any of the 1,000 trials.

### Choosing a threshold

The calibration search tested conditional score cutoffs of 0, 0.5, 0.75, 0.90, 0.95, 0.99, 0.995 and 0.999 crossed with mass cutoffs of 0, 0.1, 0.5, 0.9 and 0.99. It maximized directly accepted positives subject to at most one false positive among 200 calibration negatives. No pair achieved that limit while keeping any correct direct acceptance. The fallback defers every C to verification. No second inference ran, and this policy is not enabled on the Mac.

| Split | Hits | False positives | Median / p95 HTTP time |
| --- | ---: | ---: | ---: |
| Calibration | 196/200 | 72/200 | 131 / 140 ms |
| Held out | 296/300 | 114/300 | 131 / 143 ms |

Elapsed time covers the HTTP call and JSON response parsing. It excludes drawing, PNG encoding, request construction, capture and pointer placement. There were 1,000 completions, 1,000 vision launches and no reused prefix tokens.

| Negative case | Incorrect C out of 50 |
| --- | ---: |
| Matching button below the proposed point | 49 |
| Disabled appearance | 29 |
| Similar spelling | 19 |
| Heading | 13 |
| Status text | 3 |
| Unrelated button | 1 |

The false-positive rate was 38% on this deliberately difficult mixture. Its prevalence in normal use is unknown. The median conditional C score was 0.9954 for correct proposals and 0.9399 for false confirmations. The 95th percentile of false confirmations reached 0.99988.

The following diagnostic cutoffs use the held-out set and ignore mass. They illustrate the trade-off and did not determine the selected policy.

| Minimum conditional C | Accepted positives / 300 | False positives / 300 | Deferred / 600 |
| --- | ---: | ---: | ---: |
| None | 296 | 114 | 0 |
| 0.95 | 228 | 52 | 130 |
| 0.97 | 215 | 43 | 152 |
| 0.99 | 174 | 35 | 201 |
| 0.999 | 109 | 17 | 284 |
| 0.9999 | 49 | 5 | 356 |

Deferring every C would send 410 of 600 requests for another check and accept no points directly. Even zero observed errors among 300 negatives would give a one-sided 95% Wilson upper bound of about 0.89%, above the 0.5% target.

## Adaptive regions

The optional Mac path keeps native detail up to 4,096 pixels on the long edge. It finds changes on a 256×192 thumbnail, groups nearby components, and can expand a single changed glyph to a surrounding rectangle using contrast along its edges. It uses normalized centers and original pixels for the final crop. The ordinary full-image cap still applies on fallback. No application-specific rules are used to find the regions.

The [Spark Flow check](../fixtures/spark-flow/manifest.json) simulates revealing a control or distractor by masking it in a previous image. That setup supplies favorable locations. It cannot establish end-to-end localization accuracy or timing on a live application.

- The full-image control at 720 px repeatedly scored 11/12, mistaking the Saved status for a Save button.
- The [first adaptive run](adaptive-fixtures.txt) rejected Saved but missed Set, scoring 11/12. [Two repeats](adaptive-repeat.txt) scored 12/12. These three checks varied a frame number before the crop, as the live timing test does.
- The fixture check now uses the ordinary prompt without that frame number because it measures correctness only. The [ordinary prompt](adaptive-untimed.txt) scored 12/12 on the same twelve questions, with all twelve using a crop. Repetitions are not independent samples.

Run `swift mac/qwendive.swift --check-fixtures --adaptive` to compare both routes without opening a window. The command exits nonzero when either route misses a query, including the known full-image error.

### Live table on macOS

The [first comparison](adaptive-live.txt) exposed extra local work when comparing larger thumbnails in interpreted Swift. The client now skips identical blocks with a byte comparison before applying the existing channel thresholds. The [final run](adaptive-final.txt) used the same optimized code for both modes, in standard, adaptive, adaptive, standard order.

```sh
python3 mac/live_check.py --stream --delta --max-edge 640 --micro
python3 mac/live_check.py --stream --delta --max-edge 640 --micro --adaptive
python3 mac/live_check.py --stream --delta --max-edge 640 --adaptive --challenge
```

The 80×26 pt button appeared in each of three rows twice per method across the two runs. The test clock starts at the draw timestamp and ends at the overlay update. Startup counts toward correctness only. Reported medians average the two middle observations for each set of six rounded times.

| Method | Correct scenes | Crop decisions on appearances | Median appearance | Range | Below 200 ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard | 14/14 | 6/6 | 161.5 ms | 150–182 ms | 6/6 |
| Native detail | 14/14 | 4/6 | 186.5 ms | 171–340 ms | 4/6 |

Both first-row appearances in adaptive mode used full localization. The four confirmed native crops measured 188×96 pixels, compared with 120×64 in standard mode. The larger thumbnails can pick up unrelated changes, including the test window's scene counter. These short trials do not isolate every source of timing variation. The standard path remains the default for delta requests.

The adaptive challenge still scored 5/7. A crop confirmed Continui in 190 ms, and full localization pointed to a plain Continua heading. All five final runs together completed 35 requests with 35 vision launches and no reused prefix tokens. The next experiment should test whether the proposed point lies inside a control independently of label recognition, then verify the exact text of ambiguous controls. Keep the overlay click-through while these errors persist.
