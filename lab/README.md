# Earlier experiments and reproduction commands

[Start here for the current Venus demo](../README.md) · [Benchmark index](../results/README.md)

These are the earlier Qwen, MiniCPM-o and Venus experiments. Their launchers require different models and services. The main setup provisions Venus only. Run module commands from the repository root.

Can a local vision model find a control, change the right record and stop? The [web experiment](../results/web.md) lets Qwen choose actions from full screenshots of an isolated page. The earlier benchmarks score synthetic scenes and labeled screenshots. The [Mac pointer client](../mac/README.md) remains visual only.

## Desktop and private inference server

Launch [QwenDive Live](../mac/desktop.command) to share a selected display and raw microphone audio with the Spark. The Mac shows live captions and local notes. Sharing starts from the panel. For a limited test, open [Northbank](../mac/venus-live.command) instead. Both clients connect to the same single-session GPU worker over SSH. See [the server protocol and replay instructions](../realtime/README.md) and [the pause experiment](../results/realtime.md).

## Continuous session experiment

Try [Hotel Riva 19](../mac/continuous-hotel.command) or [the invoice ledger](../mac/continuous-focus.command) on the Mac. Both launchers use `--dialogue`. Qwen interprets interruptions, maintains a list of goals and checks click coordinates against the current screenshot. Each demo runs for three minutes with fictional records. [Instructions](../mac/README.md#continuous-spark-session) · [Checks and limitations](../results/dialogue.md) · [Earlier single-goal experiment](../results/focus.md).

[Visual prefix measurements](../results/engine-prefill.md) compare the installed API with an opt-in HyperFlare checkpoint on the Spark. The Mac launchers prepare the current screenshot at speech onset using the stock API. Pass `--no-prefill` for the previous behavior.

[Incremental speech prefill](../results/speech-prefill.md) extends that prefix through provisional Parakeet text. The continuous client and replay runner support `--incremental` on stock HyperFlare and `--native-text` on the isolated patched server. [The comparison](../results/speech-prefill.md#native-text-checkpoint) found that both cost more than image caching alone for short commands. The default stays unchanged.

[Try the Mac demo](../mac/continuous-live.command) or [run a synthetic replay](../mac/README.md#continuous-spark-session). A temporary process on the Spark keeps a multimodal conversation across HyperFlare requests. Qwen receives the spoken words, accepted actions and changing screenshots directly. [Measurements and limitations](../results/continuous.md).

## Qwen4 + Parakeet v3

[Start the 60-second Parakeet trial](../mac/parakeet-live.command) or see [setup and replay](../mac/README.md#parakeet-v3-with-hex). The Mac uses the local model in Hex for Italian transcription. Qwen4 on the Spark is the only decision model. It receives text and the isolated WebKit viewport. [Speech and correction measurements](../results/parakeet.md).

## Conversational MiniCPM-o

[Compare native audio and text on the same ledger](../results/conversation.md) or [start a 30-second microphone trial](../mac/omni-chat.command). The [conversation runner](../lab/conversation_check.py) uses the [same isolated Spark setup](../omni/README.md) with a fresh screenshot after each click, in-session memory and read-only previews while speaking. The model frequently claims completion prematurely. Use fictional data only.

## Native audio and screen streaming

[MiniCPM-o 4.5 on the Spark](../omni/README.md) receives audio and screenshots directly. Run `.venv/bin/python -m lab.omni_check --suite --execute` for Italian speech, corrections and cancellation on the fictional ledger at three cadences. [Start an explicit microphone session](../mac/omni-live.command) only when ready to send voice and demo images to the Spark.

## Live Italian speech and screen test

[Start streaming speech on the Mac](../mac/voce-live.command) or see the [setup instructions](../mac/README.md#local-streaming-speech). The new [live runner](../lab/live_voice.py) uses Vosk on the Mac. Qwen on the Spark sees changing transcript hypotheses with the current invoice screenshot. It can act on the fictional ledger after an utterance ends. Speaking again invalidates pending decisions. [Initial results](../results/voice.md).

```sh
.venv/bin/python -m lab.live_voice --demo
.venv/bin/python -m lab.live_voice --mic --seconds 60
```

The first command synthesizes two utterances without accessing the microphone. The second explicitly starts the microphone. During a live session, transcription and decisions run without a confirmation dialog.

## Invoice tasks and confirmed dictation

Open the [fictional ledger](../fixtures/invoices/index.html) directly, or let [invoice_check.py](../lab/invoice_check.py) open an isolated copy. The ledger contains 36 invoices from six clients across three months. You can manually search, sort, filter, paginate, open a record and save or cancel a payment status. A run uses a fresh storage key. Only the two bundled HTML files are allowed in the runners.

From the project directory with the existing Spark tunnel on port 18895 and Pillow installed in `.venv`:

```sh
.venv/bin/python -m lab.invoice_check --suite --intent
.venv/bin/python -m lab.invoice_check --case reconcile --seed 73 --browser safari --intent
.venv/bin/python -m lab.invoice_check --goal "Mostrami solo le fatture scadute." --intent
.venv/bin/python -m lab.invoice_check --voice --intent
```

[Start the older single-goal dictation trial](../mac/prova-voce.command) from Finder or run the last command. The isolated WebKit window opens first. Focus the goal field, use your macOS Dictation shortcut, end dictation and correct the text. **Conferma** sends that goal and page screenshots to the local model on the Spark. Cancel exits without inference. System Dictation may send audio to Apple depending on your settings. In this mode macOS handles all audio. This trial uses one confirmed utterance per run. It stores the confirmed text, screenshots, trace and snapshots under `results/web/`. Use fictional data only.

The seven scored cases cover a single filter, descending sort, combined filters, empty results, an edit by invoice number, an already-paid invoice and identifying an overdue invoice by customer and issue month. Each trial starts clean. A pass requires the model to stop with F, no pending editor or menu, and the expected records, audit trail and requested filters before and after reload. The already-paid case checks for writes, not unnecessary clicks. Free-form and voice runs report the observed changes and leave `state_ok` null for human review. See [measurements and replay](../results/invoices.md).

Both runners support `--memory` (on by default for invoices, disable with `--no-memory`), `--intent` and experimental `--verify`. Memory tracks the last five screens by exact pixel hash, reports changed, unchanged or revisited screens, and blocks a repeated click at the same pixel on an identical screen. A repeated screen brings prior outcomes into the prompt. With intent enabled, Qwen supplies a short label and coordinates. Only the coordinates drive the click. No code matches the label to page elements. Verification separately asks the same model whether each screenshot proves completion and can veto a proposed finish. It performed poorly in initial tests. Invoice runs use `--check-first` behavior by default, with `--no-check-first` available for comparison. The agent can click, wait, finish or stop as blocked. It cannot type into the search field or scroll yet.

## Run a visual task on a local web app

The [accounts fixture](../fixtures/accounts/index.html) contains fictional records. It runs from disk with no dev server. The harness launches the browser and loads a fresh copy. Qwen sees the whole page, the goal in Italian and its last five actions. It generates every click coordinate and decides when to finish. The agent has no page selectors, preferred coordinates, OCR, local control detector or scripted sequence. Earlier delta and crop experiments are separate baselines.

With the Python environment below and the local model tunnel ready on port 18895, use a fresh output directory for each run.

```sh
.venv/bin/python -m lab.web_check --browser safari --seed 42 --output results/web/safari-42
.venv/bin/python -m lab.web_check --browser webkit --seed 42 --output results/web/kit-42
```

Safari requires remote automation enabled in Safari's developer settings. The command creates a dedicated WebDriver session. The WebKit alternative opens a temporary macOS window with its own nonpersistent data store. It delivers each click to the page at the predicted position. Neither adapter sends system-wide input. Only the chosen test page is in scope. Reload persistence lasts within that browser session.

Change `--seed` to shuffle the customer rows and payment options. Vary `--width` and `--height` for different layouts. Try `--name "Mario Russo" --status "Pagato"` for a different objective. Add `--check-first` to ask Qwen to check for existing completion before choosing another action. This adds no second model or hidden state check.

The runner stores pre-action PNGs, a trace of proposed actions and timings, and a summary with before and after snapshots. It stops on completion, blockage, a stale click, a third identical proposal or the step limit. A pass requires both a model finish and an exact persisted state and change history after reload. A no-op goal requires unchanged data. Test screenshots contain only the fictional page. The existing model connection sends them to the Spark.

[Abstention and native crops](../results/precision.md) · [Live latency and prefix reuse](../results/incremental.md) · [GPU measurements and Spark Flow results](../results/engine.md) · [Initial baseline](../results/spark.md)

## Try a real interface

With the existing Mac tunnel to Qwen4 on the Spark available on loopback port 18895, run this from the repository root.

```sh
swift mac/qwendive.swift --replay fixtures/spark-flow/screenshot-flow.png --label Approve
```

Replay sends only the chosen PNG and needs no screen capture permission. For a live test with a changing target and Screen Recording permission, run `python3 mac/live_check.py --interval-ms 50 --max-edge 640`. See the [Mac instructions](../mac/README.md) to choose a single application window.

To try single-token confirmation of a local change, run the two live tests below. The third command checks the three bundled Spark Flow screenshots without capturing a window. The tests exit nonzero on any wrong or missing prediction.

```sh
python3 mac/live_check.py --stream --delta --max-edge 640
python3 mac/live_check.py --stream --delta --max-edge 640 --challenge
swift mac/qwendive.swift --check-fixtures
```

## Run offline

Use Python 3.9+ with Pillow. The mock returns the ground truth after a fixed delay. It checks the harness only.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
python -m lab.qwendive burst --mock --mock-ms 120 --interval-ms 50 --output mock.jsonl
```

## Run on the Spark

Use the existing HyperFlare service from the Spark itself. Each command replaces its output file. Use a new seed range on repeat runs to avoid cached images.

```sh
export BASE=http://127.0.0.1:8894/v1 MODEL=Qwen4-35B-A3B
python3 -m lab.qwendive presence --hyperflare --base-url "$BASE" --model "$MODEL" \
  --scores --trials 60 --warmup 3 --seed 21000 --output presence.jsonl
python3 -m lab.qwendive click --hyperflare --base-url "$BASE" --model "$MODEL" \
  --size 640x360 --trials 60 --warmup 3 --seed 22000 --output click.jsonl
python3 -m lab.qwendive burst --hyperflare --base-url "$BASE" --model "$MODEL" \
  --interval-ms 200 --trials 60 --warmup 3 --seed 23000 --output burst.jsonl
```

For a Mac client, use a tunnel to the local service and set `BASE` to the forwarded URL. Use `QWENDIVE_API_KEY` only if the endpoint requires it. For a compatible vLLM endpoint, omit `--hyperflare` and `--scores`, and supply its URL and model ID.

## Experiments

### Can the model tell when a proposed point is wrong?

Run the one-token center check over 1,000 synthetic crops on the Mac through the tunnel. This uses the same prompt as the unanchored Mac crop route. It needs the HyperFlare token IDs for this Qwen4 export.

```sh
.venv/bin/python -m lab.precision --seed 572980 --output results/new-precision.jsonl
.venv/bin/python -m lab.calibrate results/new-precision.jsonl
```

The runner creates a new file and flushes every reply. For an interrupted run, reuse the command with `--resume`. The client checks case IDs and regenerated image hashes before continuing. Use a fresh seed for timings. The renderer uses the available Mac fonts and falls back to Pillow on other systems.

The analyzer fits thresholds on 400 calibration cases and evaluates them on 600 different cases. To change the split, pass the same even counts via `--calibration` and `--holdout` to both commands. The output includes a threshold comparison and a verification count. `VERIFY` marks a deferred decision in the analysis only. The client never enables these thresholds automatically.

### Prefix reuse

Measure prefix reuse through the Mac tunnel with the following command.

```sh
python3 -m lab.prefix_probe --base-url http://127.0.0.1:18895/v1 --grammar --trials 40 --output prefix.jsonl
```

The probe makes 161 serial calls for 40 scenes. It compares a full screenshot, a known tile, both reference and tile in one message, and a reference acknowledged once before each update branches from the same conversation. It records the extra setup request separately in the last summary. Use a fresh seed for timing. Specify `--seed` for repeatable images. The tile location is known in this experiment. Only the live client has to find the change.

### Synthetic screens

- **presence** asks for one token, `C` or `W`. With `--hyperflare --scores`, the trace includes the first-token probability of waiting conditional on those two tokens (`p_wait_wc`) and their combined probability in the full vocabulary (`mass_wc`). IDs 54 and 34 were verified on this Qwen4 export. These values never trigger an action.
- **click** asks for `W` or `C x y` with integer coordinates in 0–1000. The scorer maps the point back to the image and checks the actual button bounds. Change `--size` to vary visual cost.
- **burst** runs the click task on a fixed timeline. Only one request runs at a time. The newest available scene wins. Superseded inputs are dropped, late replies are marked stale and the last scene remains visible until completion. This tests replacement under load, without cancelling work on the GPU.
- Add `--dense` at 640×360 or larger to use 16 smaller buttons with similar labels and a **Continua** heading even when the target button is absent. Compare `--size 640x360` and `--size 1280x720` with the same seed to preserve the layout.
- Add `--strict-prompt` to explicitly require an exact label, ignore headings and similar spellings, and wait when unsure. This changes only the instruction.
- Add `--regex` to compare constrained decoding. HyperFlare receives a Lark grammar. The generic client sends [vLLM structured outputs](https://docs.vllm.ai/en/latest/features/structured_outputs/). A successful HTTP response alone does not prove that the server enforced the constraint.

The default scene uses four blue buttons, one per quadrant, with randomized positions and labels. The target is replaced by **Salta** on negative frames. The model sees only the PNG and instruction. A fixed seed reproduces scenes with the same Python and Pillow versions. The target split is random.

## Short coordinates and annotated images

`--compact` requests four digits, with two digits per axis in 00–99. `--percent` requests the same fields separated by one space. Its scorer accepts the unambiguous four digits with or without that space. `--percent --regex` requires the space during decoding. Both short protocols accept `W`. They are experimental. The Mac client retains the full coordinate protocol.

```sh
python3 -m lab.qwendive click --hyperflare --base-url "$BASE" --model "$MODEL" \
  --dense --strict-prompt --percent --regex --seed 53000 --trials 40 --output percent.jsonl
python3 -m lab.qwendive click --hyperflare --base-url "$BASE" --model "$MODEL" \
  --manifest fixtures/spark-flow/manifest.json --size 720x450 --warmup 0 \
  --strict-prompt --output spark-flow.jsonl
```

A [manifest](../fixtures/spark-flow/manifest.json) lists a relative PNG or JPEG under its directory, the exact button label, and an inclusive pixel rectangle in the original image, or `null` for absence. The evaluator preserves aspect ratio, scales boxes with images and runs each entry once. Only the image and prompt reach the endpoint. Use trusted images and check the destination. Results include the basename, label, box and model output. Manifest mode ignores `--trials` and excludes burst mode. Use `--warmup 0` to skip synthetic warmups.

The three 1440×900 screenshots come from the Spark Flow documentation at revision `59f4212` and retain their [license](../fixtures/spark-flow/LICENSE). The 12 queries share three images. Use them as regression cases.

## GPU profiling

Use [profile_gpu.py](../lab/profile_gpu.py) on an exclusive loopback endpoint with the [HyperFlare patch](../patches/hyperflare-graph-timing.patch). The deployed service remains unpatched. The profiler measures changes in Prometheus counters before and after each request. It rejects missing timings, inconsistent graph counts, concurrent completions and resets. It supports serial click and presence modes. See the [experiment setup](../results/engine.md) for reproduction details.

## Reading the trace

Times start when a pre-rendered PNG becomes available. They include queueing, serialization, HTTP and model work. Capture, PNG rendering, speech and cursor display are excluded. The initial warmup requests are discarded.

| Field | Meaning |
| --- | --- |
| `first_ms` | First nonblank visible SSE content. Role and reasoning chunks are skipped. |
| `action_ms` | Complete syntactically valid reply at stream finish, including wrong answers and waits. |
| `fresh_hit_action_ms` | Summary restricted to correct positive responses before the scene changes. |
| `accuracy` | Correct decisions over sent scenes, including stale replies. Errors and malformed replies count against it. |
| `fresh_correct` | Correct, timely decisions including waits. Divide by all scenes for useful coverage. |
| `false_positives / idle` | Clicks on sent negative scenes. Inspect errors, invalid outputs and drops separately. |

Percentiles use nearest rank. Inspect `fresh_hits` together with target count and drops. An accurate answer can arrive too late to use. JSONL includes the seed, ground truth, raw reply and timing for each scene. It contains no image bytes or credentials.
