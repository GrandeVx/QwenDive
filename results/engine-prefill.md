# Reusing the visual prefix during speech

15 December 2026 · GB10 · Qwen4-35B-A3B-NVFP4 · [fixed-output requests](engine-prefill.json) · [speech replays](engine-voice.json)

## The change

The original request contains the latest screenshot, followed by a changing speech transcript and timestamp. Keeping the PNG on the Spark saves network traffic but normally recomputes vision for each revision. Two policies reuse the visual prefix.

- **Advance prefill** uses the unmodified chat endpoint. On voice activity it sends the same history and image followed by the opening of the JSON speech field. It continues the last message without the generation prompt and discards the single generated token. The result cannot be acknowledged or executed. The next transcript can reuse this exact prefix. This is the default in the continuous client.
- **Native checkpoint** uses the [HyperFlare patch](../patches/hyperflare-image-checkpoint.patch). The patched service recognizes `chat_template_kwargs.cache_last_image=true`. Before rendering, it removes this option. After expanding the vision tokens it makes the end of the last image the preferred checkpoint, while keeping earlier eligible boundaries. The existing anchor policy applies, including its zero-budget rule. The client sets the option on provisional speech only. This avoids an extra inference request at onset but the first partial must pay for vision. The server still handles each update as a separate request.

An ordinary image hint on the installed Messages endpoint did not skip vision in the initial check. A boundary hint alone does not guarantee a retained checkpoint. The patch can displace a later message boundary, so use it only when the text following an image changes frequently.

## Isolated comparison

The test binary was built from a separate copy of the deployed HyperFlare checkout at f705086b, preserving its existing recipe scheduler changes. All three arms used the same binary and the existing verified core on loopback 18894, one concurrent request, 43G memory limit, zero host prefix memory, RAM embeddings, throughput scheduler, seven DFlash2 drafts and adaptive verification. The deployed service continued on 8894 with its original settings. The isolated server used different resource limits. No production service or model files were replaced.

The [probe](../lab/prefill_check.py) ran on the Spark. It varied six speech suffixes per 1120 × 740 synthetic frame, with three frames per arm and a replacement frame after each series. Separate numeric session tags prevented cross-arm hits. The order rotated. A grammar forced W to control for output length. Every measurement required exactly one new admission and one completion, with no failure or cancellation. Measurements include local HTTP and decoding, excluding metrics reads, capture, SSH and speech recognition.

| Policy | Median of updates 2–6 | Combined time for 18 decisions including preparation | Vision launches | Replacement frames re-encoded |
| --- | ---: | ---: | ---: | ---: |
| Standard | 409 ms | 7,410 ms | 18 | 3/3 |
| Advance prefill | 90 ms | 2,692 ms | 3 | 3/3 |
| Native checkpoint | 92 ms | 2,626 ms | 3 | 3/3 |

Each median uses 15 updates. The combined times include the cold start of each series and three additional preparation requests for advance prefill. Replacement probes are separate. A native hit covered 1,016 tokens including the 805 image tokens. The 2 ms difference between the two warm medians is too small to draw a ranking from this sample.

## Italian speech and free actions

The [replay runner](../lab/continuous_check.py) used the same two synthetic Alice clips and seed 73 as the [previous session](continuous.md), with 480 ms partial transcription cadence, three images and early clicks enabled. Each arm ran once per inserted pause, in standard, native, then advance order. All arms used the same isolated process and may have benefited from previous requests. The first advance preparations took only 47, 14 and 15 ms, so this is not a cold-start comparison.

| Policy | Partial replies received | Median backend ms for those replies | Cancellation attempts | Clicks before final transcript | Tasks passed |
| --- | ---: | ---: | ---: | ---: | ---: |
| Standard | 8 | 408.5 | 10 | 0 | 2/3 |
| Advance prefill | 15 | 220 | 5 | 3 | 2/3 |
| Native checkpoint | 17 | 117 | 7 | 2 | 2/3 |

These medians omit cancelled and stale work and mix different answers. Early clicks can land during silence. The fixed-output probe isolates inference cost better. The model still stopped prematurely after selecting Pagata without March in every 200 ms case. All six longer-pause cases passed. No invoice changed. The 2.4 s case took longer from the last transcript to completion in both optimized arms. Faster provisional predictions do not guarantee faster task completion.

## Reproduction

Apply the patch in a separate copy of the exact recipe checkout. Use the same toolchain and trust configuration as the [isolated profiling experiment](engine.md). The Qwen3.8 test template is a dependency of the upstream unit test only. The live model is Qwen4.

```sh
git apply --check --whitespace=error-all "$DIVE/patches/hyperflare-image-checkpoint.patch"
git apply "$DIVE/patches/hyperflare-image-checkpoint.patch"
cargo build --release --locked --offline --manifest-path flare-cli/Cargo.toml
python3 tests/frontend/prepare_templates.py --recipe qwen38 --output "$PWD/test-templates"
FLARE_TEST_TEMPLATE_DIR="$PWD/test-templates" cargo test --offline --locked \
  --manifest-path helios/Cargo.toml --features server,runtime-core --lib -- \
  preserved_message_anchor_retains_interior_boundary non_preserved_continuation \
  messages_image_hints_end_after_expansion cache_controls_do_not_change_other_protocols
```

With the isolated server running and no competing requests on 18894, run the fixed probe on the Spark with Pillow installed. Keep the probe alongside `spark_session.py` and `qwendive.py`. Use a new output path and session tags for each run.

```sh
python3 -m lab.prefill_check --trials 3 --seed 3384692096 --output bench.json
```

On the Mac run the following from the project directory. Each replay writes the report before returning nonzero if any case failed. No microphone is involved.

```sh
.venv/bin/python -m lab.continuous_check --isolated --no-prefill --early --images 3 --output results/web/standard
.venv/bin/python -m lab.continuous_check --native --early --images 3 --output results/web/native
.venv/bin/python -m lab.continuous_check --isolated --prefill --early --images 3 --output results/web/advance
```

All four targeted Rust tests passed. The isolated binary was stopped after testing. The original process on 8894 stayed active. Its HTTP API supports advance prefill without the patch. Native mode requires the separate patched server on 18894.
