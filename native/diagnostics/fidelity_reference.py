"""Generate freely with the original BF16 model on the native worker's inputs."""
import json
import sys
from contextlib import ExitStack
from pathlib import Path

import numpy as np
from PIL import Image
import torch

import worker


@torch.inference_mode()
def main():
    torch.set_num_threads(4)
    root = Path("/work/input")
    forced = json.loads((root/"forced.json").read_text())
    audio = np.fromfile(root/"audio.pcm", dtype="<i2").astype(np.float32)/32768
    blocks = audio.reshape(-1, 16000)
    if len(blocks) != len(forced):
        raise ValueError("Missing controls")
    model = worker.load("/venus/Realtime-Venus-Omni")
    model.reset_session(reset_token2wav_cache=True)
    d = model.as_duplex(generate_audio=False, chunk_ms=1000, first_chunk_ms=1035,
                        sliding_window_mode="basic", basic_window_high_tokens=8000,
                        basic_window_low_tokens=6500)
    prompt = "Streaming Omni Conversation."
    d.prepare(prefix_system_prompt=prompt)
    ids = list(map(int, Path("dialogue-1s/prompt").read_text().split()))
    if ids != list(d.tokenizer.encode("<|im_start|>system\n"+prompt+"<|im_end|>", add_special_tokens=False)):
        raise ValueError("Mismatched system tokens")
    with ExitStack() as stack:
        log = stack.enter_context(open("/out/reference.jsonl", "w"))
        per_token = "--n2" in sys.argv
        record = per_token or "--n1" in sys.argv
        if per_token:
            choices = stack.enter_context(open("/out/choices.jsonl", "w"))
            raw = stack.enter_context(open("/out/choices.f32", "wb"))
            decode = d.decoder.decode
            policy = dict(banned=sorted(d.decoder.forbidden_token_ids or []),
                          special=sorted(d.decoder.special_token_ids),
                          chunk=d.chunk_eos_token_id, listen=d.listen_token_id,
                          bos=d.tts_bos_token_id)
            Path("/out/policy.json").write_text(json.dumps(policy))

            def record_choice(logits, **kwargs):
                if (kwargs["mode"] != "greedy" or kwargs["listen_top_k"] is not None
                        or kwargs["listen_prob_scale"] != 1 or kwargs["text_repetition_penalty"] != 1.05
                        or kwargs["text_repetition_window_size"] != 512):
                    raise ValueError("Unexpected decoding policy")
                logits.flatten().float().cpu().numpy().tofile(raw)
                recent = sorted(set(d.decoder.generated_tokens[-512:]))
                result = decode(logits=logits, **kwargs)
                print(json.dumps(dict(step=i, index=len(d.total_ids)-offset, recent=recent,
                                      open_turn=not d.current_turn_ended, selected=int(result.item()))),
                      file=choices, flush=True)
                return result

            d.decoder.decode = record_choice
        if record:
            tape = stack.enter_context(open("/out/history.bin", "wb"))
            scores = stack.enter_context(open("/out/reference.f32", "wb"))
            embeddings = []
            feed = d.decoder.feed

            def capture(x, *args, **kwargs):
                embeddings.append(x.detach().reshape(-1, 4096))
                return feed(x, *args, **kwargs)

            d.decoder.feed = capture
            np.asarray([len(ids), *ids], dtype="<i4").tofile(tape)
            for token in ids:
                d.decoder.embed_token(token).cpu().float().numpy().tofile(tape)
        for i, block in enumerate(blocks, 1):
            image = Image.open(root/f"{i}.png").convert("RGB")
            if record:
                embeddings.clear()
                start = d.decoder.get_cache_length()
            result = d.streaming_prefill(audio_waveform=block, frame_list=[image], max_slice_nums=1)
            if not result["success"]:
                raise RuntimeError(result)
            parts = [t for t in d._current_unit_prefill_tokens if isinstance(t, tuple)]
            if parts != [("img", 64), ("audio", 10)]:
                raise ValueError(parts)
            d.force_listen_count = d._streaming_generate_count + 1 if forced[i-1] else 0
            if record:
                prefill = torch.cat(embeddings)
                embeddings.clear()
                d.pending_logits.flatten().float().cpu().numpy().tofile(scores)
                offset = len(d.total_ids)
            reply = d.streaming_generate(decode_mode="greedy", max_new_speak_tokens_per_chunk=16)
            row = dict(step=i, listen=reply["is_listen"], end=reply["end_of_turn"],
                       text=reply["text"], context_tokens=d.decoder.get_cache_length())
            if record:
                tokens = list(map(int, d.total_ids[offset:]))
                history = [u["length"] for u in d.decoder._unit_history]
                final = row["context_tokens"]
                retained = len(history)
                drop = start + len(prefill) + len(tokens) - final
                row.update(start=start, drop=drop, retained=retained, ids=tokens,
                           forced=forced[i-1], prefill=len(prefill), embedded=sum(map(len, embeddings)))
                if final != len(ids)+sum(history) or len(prefill) != 77 or len(tokens) != row["embedded"]:
                    raise ValueError((row, history))
                np.asarray([start, drop, final, retained, len(tokens), *tokens], dtype="<i4").tofile(tape)
                prefill.cpu().float().numpy().tofile(tape)
                torch.cat(embeddings).cpu().float().numpy().tofile(tape)
            print(json.dumps(row), file=log, flush=True)
            if i % 20 == 0:
                print(i, row["context_tokens"], flush=True)


if __name__ == "__main__":
    main()
