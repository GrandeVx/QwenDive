"""Dump the pinned BF16 duplex prefill and generated history for paired replay."""
import json
from pathlib import Path

import numpy as np
from PIL import Image
import torch

import worker

ROOT = Path("/work")
OUT = Path("/out")


def trace(model, name, period):
    model.reset_session(reset_token2wav_cache=True)
    d = model.as_duplex(generate_audio=False, chunk_ms=period, first_chunk_ms=period+35,
                        sliding_window_mode="basic")
    prompt = (ROOT/"native/actions.txt").read_text().strip()
    d.prepare(prefix_system_prompt=prompt)
    ids = list(map(int, Path("actions").read_text().split()))
    assert ids == d.tokenizer.encode("<|im_start|>system\n"+prompt+"<|im_end|>", add_special_tokens=False)
    image = Image.open(ROOT/f"media/{name}.png").convert("RGB")
    pcm = np.fromfile(ROOT/f"media/{name}.pcm", dtype="<i2").astype(np.float32)/32768
    records = []
    feed = d.decoder.feed

    def capture(x, *args, **kwargs):
        records.append(x.detach().reshape(-1, 4096))
        return feed(x, *args, **kwargs)

    samples = period*16
    prefix = OUT/f"{name}-{period}"
    with open(f"{prefix}.jsonl", "w") as log, open(f"{prefix}.bin", "wb") as data:
        for i, block in enumerate(pcm.reshape(-1, samples)):
            records.clear()
            d.decoder.feed = capture
            result = d.streaming_prefill(audio_waveform=block, frame_list=[image], max_slice_nums=1)
            d.decoder.feed = feed
            if not result["success"]:
                raise RuntimeError(result)
            parts = torch.cat(records)
            assert parts.shape == (67 + period//100, 4096), parts.shape
            logits = d.pending_logits.flatten().float().clone()
            n = len(d.total_ids)
            reply = d.streaming_generate(decode_mode="greedy", max_new_speak_tokens_per_chunk=16)
            tokens = d.total_ids[n:]
            assert tokens[-1] == d.tokenizer.convert_tokens_to_ids("</unit>")
            parts.cpu().float().numpy().tofile(data)
            np.array([len(tokens), *tokens], dtype="<i4").tofile(data)
            row = dict(step=i+1, listen=logits[d.listen_token_id].item(), speak=logits[d.speak_token_id].item(),
                       top=logits.argmax().item(), ids=tokens, text=reply["text"], end=reply["end_of_turn"])
            print(json.dumps(row), file=log, flush=True)
            if tokens[0] != d.listen_token_id:
                print(name, period, i+1, row, flush=True)
    print("done", name, period, i+1, flush=True)


@torch.inference_mode()
def main():
    torch.set_num_threads(4)
    model = worker.load("/venus/Realtime-Venus-Omni")
    for period in (500, 1000):
        for name in ("search", "channel"):
            trace(model, name, period)


if __name__ == "__main__":
    main()
