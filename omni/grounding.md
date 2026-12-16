# Grounding experiment for Realtime-Venus-Omni

Proposed experiment, 16 December 2026. No training has run. The [checkpoint](https://huggingface.co/inclusionAI/Realtime-Venus/tree/4446d79ab89d0fbe8e1ded7ef69bce8183bfcad7) is pinned to the same revision as the English replay.

## 1. Diagnose before training

In the first replay the model answered spoken questions about names correctly. All four predictions for two button placements fell outside the requested button. The two placements share one design and the two decoders share one model. This sample cannot distinguish a coordinate convention problem from a visual localization problem.

Start with a fixed set of unseen screens. On each screen, move the target to a different position, swap two labels without moving the controls, and remove the target. Reuse identical recorded instructions across variants. Test three tasks in separate sessions so answers cannot leak between them.

- Ask which row and control match the request. This tests identification without requiring coordinates.
- Ask for the approximate region and then a normalized point, in separate runs. Use a simple unit-square convention, origin at the top left. Check for systematic axis, scale or image-padding errors against the exact PNG. A small calibration split can identify an encoding error. Freeze the convention before evaluation.
- Compare the current one-slice input with increased visual detail from the same frame. Check image token counts, memory and latency. If the target cannot be read at the current resolution, investigate that first.

## 2. Make training labels offline

Begin with a proposed 2,000 distinct examples spanning tables, forms, menus, toolbars and calendars. Vary window sizes, zoom, typography, button positions, UI language, label overlap and speaker. Include absent, ambiguous, disabled and disappearing targets. Hold back entire apps, component libraries, speakers and repeated layouts before any training or prompt tuning. Keep the existing English replay as a regression check only.

A fixture generator may inspect the DOM to label a rendered target. Record the device scale, viewport, any crop, visible hit region and PNG dimensions together. Reject occluded or stale samples. For irregular controls choose a point well inside the visible hit region. Validate the annotation by projecting it back into the PNG. The inference input is exclusively audio, images and the generic system instruction. No selectors, boxes, answer strings or element maps enter the model context.

For the original 768 × 480 synthetic screen, the first Review button spans (530,144)–(716,208). The center (623,176) maps to C 811 367 on a 0–1000 scale. When the customer moves to row two, the answer becomes C 811 592. Score any point inside the correct visible control. An exact string match would penalize other correct points.

## 3. Adapt a single model

- Freeze the base weights. On the downloaded files, the 36 language layers each contain a 4096 × 4096 query projection and a 1024 × 4096 value projection. Rank-16 LoRA on just these 72 matrices adds 36 × 16 × (4096 + 4096 + 1024 + 4096) = 7,667,712 trainable parameters. Scope the modules to llm.model.layers.*.self_attn.{q_proj,v_proj}. Keep speech, vision, resampler and synthesis frozen initially. Test a separate resampler adaptation only if small-control accuracy remains weak.
- Start with a tiny overfit check on 32 records. Verify gradients, projection back to pixels, checkpoint reload and adapter-off parity. Measure peak training memory on the GB10 separately from inference. Pilot with batch size one, gradient accumulation and checkpointing if supported.
- First train the answer on a completed spoken instruction plus one image. Mask input tokens and supervise only the intended action response. Keep general question-answer examples to detect and limit loss of dialogue ability.
- Then train short causal episodes with the same one-second audio and image ordering and native listen, speak and turn boundaries used at inference. Include silent intervals, mid-utterance corrections, backchannels, cancellations and newly visible targets. No future speech or screen may affect an earlier label. Use native listening for inactivity. Keep observation and pointer instructions distinct. A hard stop in the client must still invalidate pending actions.

## 4. Decide on evidence

Run adapter off and on with identical held-out audio, images, decoding and seeds. Report per-app target hit rate, wrong-control rate, abstention on missing targets, action proposals after cancellation, time to the first correct point from the end of the spoken request, and the original question-answer and change-detection scores. Report misses separately from latency. Measure queue delays and missed one-second deadlines. Keep a virtual pointer until held-out results support any stronger behavior. A small zero-error sample cannot establish safety.

Method references include [UITron-Speech](https://arxiv.org/abs/2506.11127) for speech-conditioned action training and [LoRA](https://arxiv.org/abs/2106.09685) for low-rank adaptation. [ScreenSpot-Pro](https://arxiv.org/abs/2504.07981) is an additional external grounding test. Report any synthetic speech adaptation of that benchmark separately.
