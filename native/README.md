# Native realtime inference on GB10

[Live measurements](../results/runtime.md) · [Inference architecture](../docs/design.md) · [Python reference](../realtime/venus_stream.py)

This is the optional inference process for **Native Desktop** and **Native Studio**. It runs the Venus speech encoder, visual encoder and language decoder in a single C++ process with CUDA. The Mac retains its Swift interface and Python media controller. The Spark needs Python during conversion. It starts the compiled executable directly for each native session.

## Install on a provisioned Spark

Follow the [setup guide](../docs/setup.md) first. Use the same NVIDIA image, checkpoint and trusted SSH destination. Allow around 20 GiB additional free storage plus headroom. The installer targets SM 12.1, the PyTorch 26.07 container and the exact Venus geometry checked in [export.py](export.py). The encoder graphs and LibTorch operators are version-specific. Re-export and retest after changes to the checkpoint or image.

```sh
bash native/install.sh
./demo.command native-studio
./demo.command native-desktop
```

Launch one mode at a time. Native Studio waits for a button before enabling the microphone. Native Desktop shares one display only after confirmation. The original `studio` and `desktop` commands still select the reference service. Closing the SSH connection stops the native process. There is no listener or automatic fallback.

The [installer](install.sh) refuses to overwrite an existing installation. It compiles in a private staging directory, converts weights offline, checks startup and moves the result to `~/qwendive-native`. Keep the converted files private. Treat the checkpoint, conversion code and generated TorchScript modules as trusted executable inputs. The [launcher](run.sh) uses an exclusive lock, a read-only mount and a container without IP networking. A second native session receives a busy response. The reference service uses a separate lock, so avoid running both on a busy GPU.

## Synchronized Mac control

After installing [speech revision](#incremental-speech-revision), run these commands on the Mac. Skip the first command if the synchronized control worker is already installed. Both installers refuse to overwrite existing profiles.

```sh
bash native/install-sync.sh
bash native/install-sync.sh dialogue
./mac/native-sync.command
```

Select a profile before sharing. Stop the session before switching. Both profiles transmit microphone audio and the entire selected display to the Spark. The Mac logs timing and state, without storing the audio, screen or answers.

- **Conversazione · Solo lettura** opens by default. This worker lives in `~/qwendive-native/dialogue`. It reuses the synchronized media protocol with a separate tokenized `Streaming Omni Conversation.` prompt. It requires the original checkpoint tokenizer and installed tokenizers package at setup. The client accepts captions only. It never requests Accessibility or dispatches model commands. You can manually pin a caption.
- **Controllo Mac · Sincronizzato** uses the original `~/qwendive-native/sync` worker and action prompt. Accessibility and confirmation are required for real clicks and field edits. The Mac ignores unsolicited output before the first acoustic onset. The original control worker may still store those tokens in its own history.

The conversation worker uses `--sync-dialogue`. Before the first acoustic onset it processes the media normally and restricts the decoder to LISTEN at each 500 ms boundary. An onset is an energy threshold, so noise can trigger it. Afterwards Venus chooses whether to respond. Neither profile parses spoken commands or forces an answer. Both reuse the five-block speech window and need a further 100 ms of audio for synchronization. See the [replay and limitations](../results/sync.md).

## Incremental speech revision

See the [comparison with fixed 100 ms audio](../results/revision.md) before enabling this experiment.

The [optional Mac control launcher](../mac/native-revision.command) uses a separate worker and speech graph under `~/qwendive-native/revision`. It shares the existing checkpoint, prompt, MLP library, visual encoder and exclusive session lock. The ordinary launcher still runs the original worker. Both require the user to approve every click and edit.

To reproduce from the Mac, provision both the original Venus checkpoint and the base native worker as above. The first command benchmarks temporary artifacts only. The second runs the same benchmark and installs the isolated variant after validation. Run one of them.

```sh
bash native/diagnostics/run.sh revision
bash native/diagnostics/run.sh revision --install
```

Launch `mac/native-revision.command` after installation. The installer refuses to overwrite an existing revision. Source and converted graph must agree on variable-length updates. The worker's `--audio-window` accepts 1–5 blocks and defaults to 1. Only the actions profile uses revision.

### What changes in memory

- Every 20 ms of PCM enters the existing stream. Every five packets trigger one encoder update. The 100 ms hop adds five speech positions and one pooled token.
- With a five-block window the speech graph processes 5, 10, 15, 20 and 25 positions in succession. Old provisional keys and values are overwritten, never appended twice. The mel spectrogram still advances once per hop. The maximum newly available right context is 400 ms for the first block and zero for the last.
- Only pending audio is revised. At 500 ms the language model receives the five latest embeddings together with the images. The next update starts a new unit. No committed language KV, generated text or issued action is rewritten.
- This spends more work on recent speech without extending the decision interval. Only the final embeddings in each unit affect the decoder. The earlier ones could support a future low-latency decision path. This prototype does not make the decoder react every 100 ms.

## Mac control

[Diagnostic replay](../results/logits.md) compares raw listen and speak preferences with the original Venus decoder and separates them from actual text output.

The [control launcher](../mac/native-actions.command) selects native profile 6 (`actions`) with a [dedicated prompt](actions.txt). The matching worker and tokenized `actions` file are both required. It shares the 500 ms autonomous scheduler, encodes speech every 100 ms and retains up to three changed images per unit. It does not use the adaptive speech bias, turn gate or repetition reset. Each decision allows up to 16 output tokens. After a model-selected action prefix, the decoder constrains the coordinate syntax. Audio and images keep arriving while the user reviews a proposal.

Only complete, current proposals reach the Mac. The host checks frame identity, voice revision and session. The pink marker is a preview. The panel retains a single proposal for up to 12 seconds. A new voice onset, a different captured frame, a reset or stop cancels it. Even an unrelated animation can invalidate an action. Keep the display still and the panel away from the target. During control, the system cursor and QwenDive panels are excluded from the input. Check every target before approving. Changes between captures can still make a click land elsewhere.

An approved click moves the system pointer and posts a left click. An approved write replaces the value at the indicated position through Accessibility on standard text fields or text areas, excluding secure fields. Custom controls may refuse it. No shell, clipboard or arbitrary keyboard shortcuts are exposed. A submitted click does not establish success. Venus must observe the next screen for each further step. Multi-step completion is unproven.

## Continuous observation profiles

The [continuous launcher](../mac/native-continuous.command) selects `open` in the same Mac app. The original launchers keep their defaults. All new profiles use overview images and the Live prompt. They have no Studio execution privileges. [Experiments and limitations](../results/continuity.md).

| Start ID | Profile | Decision policy |
|---:|---|---|
| 2 | vision | Keep intermediate frames, baseline speech gate |
| 3 | open | Model choice every 500 ms |
| 4 | fast | Model choice every 200 ms, experimental |
| 5 | responsive | Listen during speech, then allow one response per voice turn with an early release boundary and caption previews |

In `responsive`, the worker continues to commit media while speech is active. The first release after at least 200 ms of voiced samples gets a one-time speak bias. An explicit turn terminator closes the chunk immediately. Two consecutive nonempty replies with exactly the same bytes set `duplicate` on the second completion or at the next onset if a turn terminator was missing. Both answers reach the user. Within a turn, an exact repeat of the last nonempty chunk (at least eight bytes and four decoder steps including control tokens) sets `loop`. The worker withholds matching preview prefixes, rolls back the repeated chunk, closes the response window and reports a stall. It never turns a partial response into a completed command. On the next voice onset, `recovered` marks a reset of dialogue KV and token penalties. The prompt, pending media, encoder state and local pinned notes survive. This heuristic can lose relevant history after a legitimate repetition. It cannot catch paraphrases. The desktop records these flags without logging the caption text.

These profiles retain up to three distinct successive frames per unit. On bursts the oldest excess frame is dropped. A still frame is replayed from the current embedding. An ordered list of committed frame IDs travels in `observed_frames`. Nonterminal `partial` replies carry the cumulative text of the current block. They leave the request in flight. A final result consumes exactly one acknowledgement. Cancelled or stale previews must be discarded.

## Runtime boundary

1. [NativeLink](../realtime/link.py) sends binary media over SSH. Three unsigned little-endian 32-bit words encode operation, index and byte count. Operation 1 starts or resets a session (0 for Live, 1 for Studio, 2–5 for observation profiles, 6 for Mac control). Operation 2 carries a changed RGB-compatible PNG up to 1280 pixels on either edge. Operation 3 carries exactly 320 mono PCM16 samples. Video and audio indices start at one. Replies use the existing newline-delimited JSON protocol.
2. [The executable](main.cpp) warms the encoders before the client starts capture. [The scheduler](session.h) runs separate speech, vision and history threads on distinct CUDA streams. Every 100 ms it acknowledges five ordered packets. Up to 25 audio updates may be outstanding. Backpressure fails visibly. A pending preview may be replaced. The image at each 500 ms decision boundary is pinned, even when the writer falls behind.
3. [The encoders](media.h) use frozen tensor graphs with LibTorch. A rolling STFT revisits only the audio overlap except at the 30 s window slide. The speech cache advances by five Whisper positions per update and resets before its 1,500-position capacity. Vision resizes to a fixed 602 × 336 grid, with a 64-token overview and up to four additional 64-token tiles after speech. This can distort tall displays. Four encoded images can be reused by exact byte comparison.
4. [The decoder](language.h) implements 36 Qwen3 layers, rotary positions, grouped FlashAttention and a fixed KV cache. Multi-token MLP projections use FP8 scaled matrix multiplication. Single-vector calls use the two [CUDA kernels](venus_mlp.cu) with per-row FP8 weights. The two weight layouts coexist. Compression removes whole units and shifts retained RoPE keys while preserving the system prefix. A new picture can replace the provisional portion of the current unit.
5. The model receives audio directly. In Live HD, Studio, vision and responsive a speech-energy gate controls listening and revokes unpublished generation on a new onset. A model-initiated POINT prefix constrains coordinates. Profile 6 also accepts CLICK and WRITE prefixes. No input transcript or app-specific target lookup is used. A stalled turn expires after six empty decisions or 24 total decisions. The Mac accepts only completed, current commands. Studio acts inside its own page. Only profile 6 can request a user-approved action in another app.

The model answers with captions and optional commands. Speech output is disabled. The token table decodes individual tokens, so split multibyte characters can render incorrectly. The 500 ms decision cadence, loss of short visual events, acoustic interruptions and grounding errors remain research limitations.

## Replays

Use a fresh output filename and the synthetic fixture directory produced by the isolated probe below. The Studio runs use macOS speech synthesis and their own WebKit window. No microphone or display capture is used.

```sh
source realtime/host.sh
.venv/bin/python -m lab.native_live results/web/native-gb10 results/web/native-motion.jsonl
.venv/bin/python -m lab.native_live results/web/native-gb10 results/web/native-long.jsonl --source-images --seconds 75
.venv/bin/python -m lab.native_live results/web/native-gb10 results/web/native-interrupt.jsonl --interrupt
.venv/bin/python -m lab.native_live results/web/native-gb10 results/web/responsive.jsonl --profile responsive
.venv/bin/python -m lab.native_live results/web/native-gb10 results/web/interrupt-early.jsonl --profile responsive --interrupt
.venv/bin/python -m lab.native_flash results/web/flash.jsonl
.venv/bin/python -m lab.native_dialogue
.venv/bin/python -m lab.native_dialogue --italian
QWENDIVE_NATIVE=1 .venv/bin/python -m lab.studio_check
.venv/bin/python -m lab.native_studio
```

The [dialogue replay](../lab/native_dialogue.py) uses the macOS Samantha voice and checks four English answers, one duplicate and one recovery. The optional Italian diagnostic uses Alice and prints the captions for inspection. It has no semantic pass criterion. Both use a synthetic page, with no microphone or display capture.

The interruption probe injects sustained PCM energy at 9.18 s for Live HD and 7.30 s for the adaptive profile. It expects to overlap the first decode. A timing miss returns failure. The two-request Studio test also returns failure when the model gives an incorrect answer or fails to save the requested note.

## Original isolated operator probe

The [first experiment](../results/native.md) keeps the Python engine and substitutes only the MLP. It remains available for attribution and regression checks.

After [provisioning Venus](../docs/setup.md), use an idle GB10 with room for an additional model copy. Choose an unused directory. The command performs a native build, runs serial and paced replays and retrieves the measurement files. The remote container has no IP network and mounts the checkpoint read-only.

```sh
bash realtime/probe.sh --native results/web/native-gb10
```

The [runner](../realtime/probe.sh) expects macOS with the Samantha voice and the existing Python environment. The compiler must support `sm_121`. Expect several minutes including two model loads. To rescore the local traces without a GPU, run the following command at the repository root.

```sh
.venv/bin/python -m lab.native_report results/web/native-gb10
```

## Boundary of the native code

The [kernel](venus_mlp.cu) implements the gated feed-forward block in the Qwen3 backbone inside Realtime-Venus-Omni. It targets a single contiguous BF16 activation vector of length 4096. The intermediate size is 12288. Each warp reduces one output row, accumulating in FP32.

1. The first launch reads the gate and up matrices together, reuses the activation loads, rounds both dot products to BF16 and applies SiLU and the elementwise product. It writes one BF16 intermediate vector.
2. The second launch projects the intermediate vector back to the hidden dimension.
3. In the weight-only variant, the code reads E4M3 weights and scales the FP32 sums per output row. Activations and the intermediate remain BF16. The original weights stay resident for longer sequences and rollback.

The [bridge](adapter.py) checks layer geometry, activation, contiguity, dtype, device and alignment. The C ABI is internal and assumes those checks. PyTorch owns allocations, tensor lifetime and the current CUDA stream. The kernel issues no device-wide synchronization. The caller must keep weights alive and finish initialization before another stream uses them. These assumptions hold for the two isolated benchmark drivers. Unsupported inputs go to the original module. Multi-token prefill, attention, the output head, speech and vision encoders, token choice and scheduling use the existing implementation.

The [serial driver](bench.py) checks finite output, relative error, actual dispatch, fallback and restoration. The [motion driver](motion.py) exercises the real server scheduler with 20 ms samples, changing screens, split encoders and a single language history. Its times exclude the Mac and SSH. [The scorer](../lab/native_report.py) checks the source digests, output timing, coverage and ordering.

## What qualifies for the runtime

- Measure the isolated operator, matched decoding work and wall-clock interaction separately. Preserve the reference and repeat it after candidate runs.
- Keep a shape-specific fallback. Measure peak memory including temporary packed weights, and distinguish preparation cost from steady state.
- Report changed text, turn timing and missing answers. A faster kernel can still postpone an answer. Repeat with interruptions and short-lived visual events before enabling a new backend.
- Select an implementation for each workload. Large image prefills and one-token generation have different performance characteristics. Keep hardware specifics behind the model adapter so the client and scheduler can be reused.
