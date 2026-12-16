# Python reference service and shared client transport

[First installation](../docs/setup.md) · [Live Studio and Desktop](../README.md) · [Benchmark index](../results/README.md)

The current [C++ worker](../native/README.md) shares [the SSH client](link.py) with this service. The scheduling and precision experiments below describe the Python implementation.

**Studio** uses the Live HD pipeline with a dedicated action prompt. It can edit only the bundled WebKit workspace. The desktop modes below have no click or typing executor. The original conversation profile uses one-second packets. Live HD and Studio use 20 ms samples, 100 ms acoustic steps and 500 ms unit boundaries. The [live scheduler test](../docs/design.md#one-second-through-the-scheduler) shows how a short visual event can be lost and when the host forces listening.

The Mac owns capture, display and local notes. The Spark owns the model, pacing and conversation state. Both the real desktop and the isolated customer page use the same private service. There is one active conversation at a time.

## On this Mac

Open [desktop.command](../mac/desktop.command), choose a display and press **Condividi e parla**. The first connection after a cold start takes about two minutes. Wait for the microphone meter. macOS may ask Terminal for Screen Recording and Microphone permissions. **Ferma** ends sharing. **Nuovo contesto** clears conversation history while keeping the connection and pinned notes. The next complete audio block starts the new context. Disconnect before switching displays.

The entire selected display, including other apps and notifications, is eligible for sharing. ScreenCaptureKit excludes the panel's own process, including its notes. The microphone supplies raw mono audio. System audio is off. Results are captions. No click, keyboard or shell actions are available to the model. The launcher writes only counters, timing, audio levels and response lengths to a local file under results/web/realtime. Terminal shows the path. It does not record live media to disk.

- **Live HD · puntatore** is selected on launch. It adds turn recovery, automatic visual detail on a pause and a temporary, click-through pointer on the selected monitor. It does not move your mouse. The earlier **Memoria visiva · lab** profile remains available for comparisons.
- **Conversazione** uses the default model prompt and adaptive pacing. Try “What changed on my screen?” after switching apps.
- **Duplex 500 ms · beta** uses BF16 with 20 ms microphone callbacks and the latest screen at each half-second boundary. It can accept a new spoken question during generation. It deliberately waits for acoustic activity before answering, so it will not volunteer a comment about a silent screen change. Manual pinning works. Automatic note commands are disabled.
- **Flussi separati · beta** sends changed images independently, up to five per second, including transient content between speech packets. Audio uses the duplex microphone cadence. Only the most recent image at an audio boundary is committed to language history. This profile always processes audio, including silence, and supports manual notes only.
- **Note vocali · beta** enables an experimental prompt for NOTE|text and ERASE. Only completed responses can create or remove a local note. The model may misinterpret requests. Try “Pin a note saying Call Alex tomorrow.” **Fissa risposta** and **Rimuovi ultima** work manually in all modes. Drag a note to move it. Up to four notes stay in memory until the app closes.
- **Flusso integrale** processes every unit, including identical silent blocks. Use it to compare devices and future models.
- **Video anticipato · BF16** sends one extra preview at 700 ms of a one-second audio block when the connection is free and the image has changed. **Video anticipato · FP8** adds experimental FP8 projections. Preview images may include transient desktop content that disappears before the block ends. The model receives only the final frame. Motion can make the preview wasted work.
- **Conversazione · FP8** and **Note vocali · FP8** apply FP8 without previews. The ordinary conversation and notes profiles still use BF16. FP8 may shift which second a reply begins in. The client treats note commands exactly as in BF16.

The [fixture launcher](../mac/venus-live.command) limits sharing to the fictional customer page and a three-minute session. The desktop client has no fixed session duration.

## Running on the configured Spark

From the repository root, `bash realtime/install.sh` copies the small service and starts it using the existing GPU image, offline Venus checkpoint and Python dependencies. It does not download the model or alter the HyperFlare service. It expects the existing `~/qwendive-venus/Realtime-Venus-Omni`, the matching parent YAML and `~/qwendive-omni/deps`. The client and installer accept the same trusted SSH destination through OMNI_HOST. No server listens on the LAN. The GPU container uses a private Unix socket, an unprivileged user, read-only model/code mounts and disabled IP networking.

The service exits after about 15 minutes without a client. The next connection starts it again. A new connection gets fresh state without reloading resident weights. A busy client gets an explicit error. To update a running worker, let the session end and wait for idle expiry or stop only the qwendive-realtime container before reinstalling.

## Timing and transport

The panel captures up to five screen updates per second. In the original conversation profile audio arrives in 100 ms pieces. The client attaches the latest full frame at the end of each model block, even if the previous inference is still running. That profile uses 1,000 ms blocks at 16 kHz. A five-block queue bounds memory. Overflow or timeout stops the session visibly. The meter shows audio level, Video counts captured frames, Blocchi counts replies, Coda counts waiting blocks, and ms measures block-end to reply including queue time. Capture and inference are concurrent. The original profiles wait for each result before transmitting the next block. The split profiles pipeline media as described below.

The line-delimited JSON handshake announces the session id, protocol version, model, input formats, cadence and image size limit. Start selects a profile and pacing mode. The server advertises optional periods in profile_ms, then confirms block_ms on each ready event. Each unit contains the session id, strictly increasing sequence, base64 PCM and PNG. A null image references only the last image from the same session. No time, visual or audio context crosses sessions. Results identify the acknowledged unit and include listen/end flags, text, token counts, timing and a held flag. No application-specific state is sent.

After two seconds of quiet, the server acknowledges repeated frames without adding them to the model context while the model has no unfinished response. A changed image or a non-quiet block always advances inference. Quiet means RMS below 80 and peak below 700 on the PCM16 scale. Low-volume speech may be missed, and cursor motion or background audio can prevent holds. This compresses perceived wall-clock time. Raw mode bypasses the optimization.

## Duplex timing experiment

[Replay results and known limitations](../results/duplex.md)

In the two duplex profiles, the Mac and Spark use the same acoustic rule. Three consecutive 20 ms PCM frames at RMS 200 or higher start an interval. Eight quieter frames release it. This is a fixed energy threshold. It can miss quiet voices, interrupt on noise or stay active in loud surroundings. No transcription, intent detection or extra model is involved.

The Mac tags pending responses by speech onset and suppresses earlier captions. It continues delivering the full audio queue in order. The Spark still processes an in-flight packet to completion. When the packet containing the onset arrives, the Venus adapter reopens listening for an unfinished response and uses the native forced-listen path. It does not roll back previously committed KV or remove previous tokens. While sound remains active, the model keeps ingesting the screen and voice. After release it can answer once, then must wait for another onset. A pause inside an utterance can split it. This is a conversation experiment, not a general policy for autonomous actions.

The desktop profile takes up to two different images per second without an extra preview. The CLI-only duplex-200 profile accepts five blocks per second for load testing. The model still receives a joint audio and image unit. Local acoustic feedback operates independently. No concurrent GPU decoding is implied.

Use fresh paths. The cadence comparison uses only the conversational part of the synthetic fixture and repeats the same source PNG across each second. It measures round trips including SSH and projects serial queue delay. The motion test changes the image every block. The interruption score rejects any previous-list name after the screen change, even during the optional 500 ms silent lead-in.

    .venv/bin/python -m lab.precision_check media.jsonl
    .venv/bin/python -m lab.cadence_check media.jsonl cadence
    .venv/bin/python -m lab.realtime_check --profile duplex --rounds 8 --pause 6 --trace pauses.jsonl
    .venv/bin/python -m lab.realtime_check --profile duplex-200 --raw --motion --rounds 2 --trace motion.jsonl
    .venv/bin/python realtime/report.py pauses.jsonl motion.jsonl
    .venv/bin/python -m lab.precision_check --interrupt --profile duplex --immediate now.jsonl
    .venv/bin/python -m lab.precision_check --interrupt --profile duplex delayed.jsonl

## Independent input streams

[Latency and quality results](../results/streams.md)

The split protocol uses the same private socket and version handshake. Its availability is negotiated through profile_ms before capture. The bridge relays bytes in both directions. Each changed PNG gets a strictly increasing frame number. Every 500 ms of PCM has its own sequence number and references the final frame available at that boundary. Multiple requests can be outstanding, with up to five unacknowledged audio packets plus the bounded desktop queue. The client checks both identifiers on every reply. A session reset drains old replies without displaying them and clears the old workers and conversation state. Media never cross session boundaries.

[The scheduler](pipeline.py) has separate ordered audio and video workers. A single history thread commits events in arrival order. The Mac coalesces intermediate previews while replies are outstanding and always sends the latest image at each audio boundary. A newer frame can replace an uncommitted frame until an audio packet references it. A future frame cannot leak into an earlier answer. Audio is never coalesced. Overflow closes the session visibly. The encoder queues can make progress while a prior answer is being decoded. All jobs use the same GPU. Independent work submission does not guarantee simultaneous execution of GPU kernels.

[The Venus adapter](venus_stream.py) uses separate CUDA streams for the vision encoder and the stateful audio encoder. A shallow duplex copy owns the audio buffer and exposes native audio embeddings through a sink. The language model has a single KV writer. It consumes an ordered visual prefix and the next five audio tokens, retaining the native unit structure. Identical images reuse features, but image tokens still occupy history at each audio step. During forced listening, both known terminators are appended directly in a single forward. Generation uses the original greedy decoder only when eligible. Each response still depends on a 500 ms block. The client suppresses outdated captions without attempting to preempt an active GPU kernel.

The CLI-only split-prefix experiment can prefill one visual prefix before the next audio packet. It rewinds the uncommitted KV tail if that image changes. Only an exact match is adopted. This does not roll back previously committed conversation turns.

Synthetic replay commands use fresh output paths. The wall-clock check substitutes generated media for both microphone and screen capture. It updates the screen every 200 ms. The cadence check uses the same PNG for an entire second and runs requests sequentially, to isolate protocol effects.

    .venv/bin/python -m lab.precision_check synthetic.jsonl
    .venv/bin/python -m lab.stream_check synthetic.jsonl timed
    .venv/bin/python -m lab.cadence_check synthetic.jsonl serial --profile duplex --profile split
    .venv/bin/python -m lab.precision_check --interrupt --immediate --profile split split-interrupt.jsonl

The telemetry fields audio_ms and vision_ms are elapsed worker times for speech features and accepted visual updates. The latter includes visual prefix preparation. ready_ms measures server receipt to start of the ordered audio commit, including waits. These intervals can overlap and should not be added. videos counts accepted visual updates since the previous result. dropped counts superseded server frames cumulatively. prepared identifies a reused speculative KV prefix. delay includes transport and queue time from the end of microphone collection. No images, speech or caption text appear in the live telemetry.

## Adapting a new backend

[service.py](service.py) handles connection ownership and sequence validation. Replace the factory in its entry point and the model-specific mounts in [start.sh](start.sh). Implement the small interface in [venus.py](venus.py) with info, active, reset(profile), step(audio, image) and clear(). Keep the same meanings for partial answers, end of turn and native listening. The desktop accepts 16 kHz PCM16LE with 100 ms multiples and PNG. Extra input formats or audio output require a protocol extension. The deployment script currently packages the Venus adapter and its shared worker.

Use the same [synthetic replay](../lab/realtime_check.py) to compare backends before microphone testing. It sends fixed-duration media blocks as fast as each result arrives. Pauses are encoded as silence. This measures model behavior and per-step time, not live queue growth.

    .venv/bin/python -m lab.realtime_check --rounds 8 --pause 6
    .venv/bin/python -m lab.realtime_check --rounds 8 --pause 6 --raw
    .venv/bin/python -m lab.venus_live --check
    .venv/bin/python -m unittest discover
    swiftc -typecheck mac/desktop.swift

## Spark execution path

The protocol and scheduler stay in Python. Swift owns the panel and screen capture. The pinned Venus adapter runs BF16 tensors through NVIDIA's PyTorch on GB10. The optimized path in [venus_fast.py](venus_fast.py) applies to text output with one image and one audio block, explicit end markers and the basic window. It does not change model weights, rate, media resolution or token budget.

- Keep only the most recent image embedding per session, keyed by the exact PNG. Each active block still inserts its full set of visual tokens at the new position. This cache saves encoder work. The model's sliding KV cache is what carries earlier observations.
- Group the unit marker, image and audio embeddings into one causal forward. Group the two final control tokens after a chunk ends. Use the Qwen3 backbone and project only the final position when the sampler needs logits.
- The dynamic profile uses PyTorch's grouped-query SDPA for single-token decode without a mask. Multi-token input retains the Transformers causal masking path. The attention field records the selected implementation, not a guarantee of any specific CUDA kernel.
- Above 8,000 context tokens, expire whole units until at most 6,000 remain and realign the retained rotary keys once. The initial system prompt stays protected. Clear native export and speech synthesis history after each text step. No long-term semantic memory or model-generated summaries are added.

These changes depend on the pinned Venus internals. Revalidate them on checkpoint or Transformers upgrades. Grouped operations and rotary realignment can differ numerically in BF16. For a control run use the reference profile with the original decoder, attention and encoder. The raw flag independently disables silence holds.

    .venv/bin/python -m lab.realtime_check --profile reference --raw --rounds 20 --tail 2 --trace reference.jsonl
    .venv/bin/python -m lab.realtime_check --raw --rounds 20 --tail 2 --trace fast.jsonl
    .venv/bin/python realtime/report.py reference.jsonl fast.jsonl

Repeat with --motion --describe --rounds 4 --tail 6 and fresh trace paths to test longer answers with an image that changes every second. Replay traces contain synthetic response text and a digest of the input block. Match digests before comparing separate runs. Desktop telemetry contains neither. Percentiles use nearest rank. Projected queue is the wait implied by serial service at the negotiated cadence, starting empty. It is not a measurement of a live microphone session. Older traces without block_ms use 1,000 ms.

## Native GB10 probe

The optional [native experiment](../native/README.md) compiles CUDA C++ only inside a temporary Spark container and evaluates the single-token path against PyTorch. Use `bash realtime/probe.sh --native results/web/native-gb10` with a fresh destination and an idle GPU. This is separate from the desktop installer. [Recorded results](../results/native.md).

## GB10 cache and CUDA Graph experiments

The desktop profiles use fixed KV and FlashAttention. Use --profile dynamic to run the earlier optimized implementation with growing KV, --profile fixed for fixed KV, or --profile graphs to add CUDA Graph capture. The reference profile still runs the original Venus decoder. See [measurements](../results/gb10.md).

The direct cache adapter targets the exact Qwen3 backbone inside the pinned Venus release. It supports a single unpadded stream with full causal attention and a protected system prefix. The ordinary decoder prepares the system prompt. The adapter then copies the prefix into 8,192 fixed positions per layer (1,152 MiB of BF16 KV tensors across 36 layers). FlashAttention appends rotated keys and values and attends to the valid prefix using a device-side position. Expiration still uses Venus's own RoPE realignment. After that operation the shortened prefix is copied back to the fixed addresses. Every reset builds independent storage. Space for KV is reserved even for short sessions.

The graphs profile also captures the three recurring backbone shapes of 77 input tokens, one decode token and two end markers. Other lengths use the direct kernel eagerly. Warmup repeats only the current, uncommitted positions. Capture is lazy and counted in the packet that triggered it. Replayed output storage belongs to the graph and may be overwritten at the following replay. This path is restricted to the text-only adapter. A backend producing audio from saved hidden states needs its own lifetime management.

For reproducible comparisons, use the same voice, resolution, synthetic layout and replay pacing. Use fresh output filenames.

    for mode in dynamic fixed graphs; do
      .venv/bin/python -m lab.realtime_check --profile "$mode" --rounds 26 --raw --motion --tail 2 --trace "$mode.jsonl"
    done
    .venv/bin/python realtime/report.py --against dynamic.jsonl fixed.jsonl graphs.jsonl

The report checks input hashes, held blocks, turn boundaries and sequence continuity, then lists packets with different text or listening/end flags. Verify completed turn counts in the replay output as well.

For a separate GPU probe run `bash realtime/probe.sh` while the GPU is idle. It sends a synthetic clip and source files to a temporary directory on the Spark and uses a separate offline container with the existing weights. This loads another model copy. It runs the small-model cache test, profiles one answer block per mode with PyTorch and CUPTI, then times two first-layer projections with random BF16 inputs and temporary FP8 weight copies. Profiling adds overhead. GPU activity is the union of recorded kernel and transfer intervals, not a measure of arithmetic occupancy or achieved memory bandwidth. Operator attribution can be incomplete for graphs. Use unprofiled replays for latency.

## Precision and image preparation

The optional stage operation is negotiated via stage_image. One preview may target the next sequence. It computes vision features while the Mac continues to capture the last 300 ms of speech. It never advances the model's turn, audio buffer or KV history. The client commits it only when its SHA-256 digest matches the final PNG. On mismatch the latest frame wins. The server compares against the last committed image for silence handling. Reset and disconnect discard uncommitted previews. The transport remains ordered and the GPU handles one request at a time. Stage time may overlap audio collection, or add delay on a slow link. A second of speech still produces one model decision. stage_ms measures the earlier round trip, staged marks reuse and delay starts at the end of audio collection.

The [precision adapter](low_precision.py) replaces Q/K/V/O and gate/up/down projections in 36 decoder layers in memory. Embeddings, normalization, attention computation, speech and vision encoders, last projection to vocabulary and KV storage retain the original precision. The FP8 path uses dynamic per-tensor E4M3 scales. BF16 modules stay resident and are restored on reset and disconnect. This experiment needs additional memory for the packed weights. It is not a storage compression feature.

Run `bash realtime/probe.sh --precision results/web/precision-new` from the Mac with the GPU idle. The output directory must be new. It uses synthetic inputs, a second copy of the model inside an isolated container and the installed libraries. The precision study includes the slower-to-verify NVFP4 and mixed paths only in that isolated process. No custom build or weight export is needed. The replay clock measures synchronized engine steps without network, model loading, weight conversion or session startup. [Test methodology and results](../results/venus-precision.md).

## Progressive audio experiment

    bash realtime/probe.sh --audio results/web/encoder-run

Use a fresh output directory with a writable parent and enough spare Spark memory for a second offline copy of Venus. The command synthesizes the English fixture locally and returns the raw trace and summary. Only the probe changes the speech encoder's chunk size. The installed service, desktop, prompts, model files and 500 ms decision period are unchanged. Re-score without the GPU using

    .venv/bin/python -m lab.audio_check results/web/encoder-run/media.jsonl results/web/encoder-run/traces.log

See the [protocol and results](../results/audio-encoder.md) for the distinction between first-token availability and response latency.

## Progressive audio and language prefill

**Audio progressivo · lab** is opt-in. The Mac sends ordered 20 ms PCM packets over SSH. Every fifth packet binds the latest transmitted image and yields one acknowledged 100 ms token. The frontend keeps the last 30 seconds of pre-normalized log mel, reuses stable frames and updates the reflected edges and per-window floor. The original processor owns sample alignment, overlap and the ten-second slide.

One writer appends to Venus KV. A provisional unit contains one image prefix and up to five audio tokens. If the screen changes inside it, the writer rolls back to the start of that unit and rewrites its prefix and audio in order. A newer image cannot rewrite a closed unit. The writer groups pending tokens if another block is waiting or readiness took more than 60 ms. A decision always flushes all remaining tokens. The Mac reduces image traffic while two or more results are outstanding, checking for a new frame at least once per five tokens. Queue bounds are 25 results and 125 capture packets. Overflow stops the session.

The panel profile keeps decisions aligned to 500 ms. The CLI-only `progressive-early` variant can also close a unit on interruption or after at least 260 ms of quiet following an onset. A new onset suppresses stale replies in both profiles. This acoustic heuristic can still split a sentence. Encoding continues during generation. A single writer serializes language prefill and generation. No semantic parser or transcript is involved. Manual notes only.

To reproduce, use new output directories. The mel probe uses an isolated container. The replays use a worker that advertises progressive mode. All use synthetic media without microphone or display permissions.

    bash realtime/probe.sh --mel results/web/mel-test
    .venv/bin/python -m lab.stream_check results/web/mel-test/media.jsonl results/web/motion-test --profile split --profile progressive
    .venv/bin/python -m lab.cadence_check results/web/mel-test/media.jsonl results/web/turn-test --profile progressive
    .venv/bin/python -m lab.stream_check results/web/mel-test/media.jsonl results/web/paired-test --conversation

[Measurements and limitations](../results/progressive.md)

## Token interruption and separate visual memory

**Memoria visiva · lab** selects `flow`. Like the progressive profile, it sends 20 ms samples, encodes 100 ms of speech at a time and makes a language decision every 500 ms. The model still only emits text. Select a display and press **Condividi e parla** to start. Try asking a question in English and beginning another during a long answer. Speech activity can cancel an answer even if you are just commenting.

The receiver checks acoustic onset during decode. A later onset invalidates the response currently being written. The writer discards unpublished token state at a token boundary and closes the input as a listening unit. No running CUDA kernel is forcibly terminated. Earlier captions and committed history are preserved. The Mac also filters late packets.

The vision encoder retains up to four exact-image embeddings per session. A pending observation may be replaced until the next decision pins it. Only the writer modifies language KV. A short-lived screen between two decisions may be missed. The `frame` acknowledgement refers to the received image. `committed_frame` identifies the latest observation selected by the writer, initially zero. `videos` counts observations passed to the writer, not vision forwards. `image_hits` is cumulative. A deferred audio update is acknowledged before its eventual KV write.

The CLI also supports `preempt` (interruption with the original progressive visual policy) and `flow-graphs` (Flow with prewarmed CUDA Graphs). Use a new directory or file for each run. These experiments use only the generated speech and fictional screen fixtures.

    .venv/bin/python -m lab.precision_check results/web/flow-media.jsonl
    .venv/bin/python -m lab.stream_check results/web/flow-media.jsonl results/web/flow-motion --profile progressive --profile preempt --profile flow --profile flow-graphs
    .venv/bin/python -m lab.interrupt_check results/web/flow-media.jsonl results/web/flow-interrupt.jsonl
    .venv/bin/python -m lab.stream_check results/web/flow-media.jsonl results/web/flow-paired --conversation --profile flow --profile progressive

[Design, measurements and limits](../results/flow.md)

## Live HD

Ask questions in English. A speech onset cancels any unpublished reply. The panel shows voice activity, processing, retry, response, silence and interrupted generation. Voice activity is an acoustic estimate. There is no transcript. Background noise may trigger it. The writer closes one unit per 500 ms of input. The host forces listening during speech and when no reply is pending. A 20 ms packet is a transport unit, not a model turn.

After at least ten voiced packets, the first decision after release requests the native overview and up to four tiles of the same PNG. The checkpoint chooses the grid. A 1280 × 720 screen normally yields 256 visual tokens. Later decisions use the 64-token overview. This increases detail within the existing 1280-pixel capture limit. Full native display resolution is not transmitted. The four-entry embedding cache distinguishes overview and detail. Only the GPU writer changes KV. Additional capacity covers the largest tiled prefix at the sliding-window boundary.

The fourth eligible empty decision gives the model's speak token a one-time +5 logit bias for sufficiently long speech. It can still abstain. A turn is released after six empty decisions before any text, two consecutive empty decisions after text, or 24 decisions in total. Generation uses an eight-step per-unit budget. A timeout preserves prior context and makes the next utterance eligible. The thresholds are experimental. A long valid answer or natural pause can be cut short.

The model can emit POINT|x|y (top left origin, 0 to 1000). Only after the model chooses the marker does the decoder constrain digits and delimiters. The Mac also accepts a bare |x|y pair when Venus omits the initial word. It requires a complete response with valid coordinates and a matching observation. A persistent pink Venus badge sits halfway down the right edge of the shared display. It shows that the session is live, independent of any predicted position. The last caption stays visible through new voice onsets. The panel state identifies silence and interruptions. Only a separate ring marks a model prediction. The ring disappears after four seconds, on a changed screenshot, speech onset, reset or stop. Keep the screen still. Even cursor motion or a blinking caret can invalidate an indication. The protocol cannot guarantee that a given object was located correctly.

    .venv/bin/python -m unittest tests.test_live_hd
    swift mac/desktop.swift --self-test
    swift mac/desktop.swift --overlay-test
    .venv/bin/python -m lab.live_hd_check

The second Swift command briefly displays a synthetic point on the main monitor without capture. The last command needs an idle Spark and uses synthetic English speech and fictional images only. Read the match and hit flags separately from the end-of-turn count. Output includes synthetic answers. Live desktop logs contain neither response text nor coordinates. In Live HD, point_sent and point_rejected record dispatch and validation. overlays_shown is a cumulative count of macOS visibility acknowledgements on subsequent packets. This does not establish that the user noticed the ring.

## Visual density probe

    bash realtime/probe.sh --density results/web/density-new

Run on an idle Spark with room for an isolated model copy. No microphone or desktop access. The Mac synthesizes the same two English utterances and three fictional 2560 × 1440 channel screens. Each session asks for the subscriber count followed by its position, with a fresh context for every screen and configuration. Score the exact sole number in one completed response. Score coordinates separately against the rendered digit bounds. Missing or incomplete points count as misses.

Each session runs the Live HD model path locally on the Spark with serial inputs, full-unit prefill and no display transport. At each question the probe clears the embedding cache and measures a fresh visual pass. The input can be a 1280 × 720 copy, approximating desktop capture, or the original image. The checkpoint picks an aspect-ratio-dependent grid, so tile limits differ from actual token counts. Vision time includes PNG decoding, image preparation, GPU encoding and prefix assembly. Prefill time covers the decision input and excludes generation. Peak memory is the per-session maximum tensor allocation reported by PyTorch, including weights. These are component timings, not microphone-to-answer latency. This short synthetic benchmark does not change the live worker or its capture budget.
