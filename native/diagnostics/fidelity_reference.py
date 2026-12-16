"""Generate freely with the original BF16 model on the native worker's inputs."""
import json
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
    with open("/out/reference.jsonl", "w") as log:
        for i, block in enumerate(blocks, 1):
            image = Image.open(root/f"{i}.png").convert("RGB")
            result = d.streaming_prefill(audio_waveform=block, frame_list=[image], max_slice_nums=1)
            if not result["success"]:
                raise RuntimeError(result)
            parts = [t for t in d._current_unit_prefill_tokens if isinstance(t, tuple)]
            if parts != [("img", 64), ("audio", 10)]:
                raise ValueError(parts)
            d.force_listen_count = d._streaming_generate_count + 1 if forced[i-1] else 0
            reply = d.streaming_generate(decode_mode="greedy", max_new_speak_tokens_per_chunk=16)
            row = dict(step=i, listen=reply["is_listen"], end=reply["end_of_turn"],
                       text=reply["text"], context_tokens=d.decoder.get_cache_length())
            print(json.dumps(row), file=log, flush=True)
            if i % 20 == 0:
                print(i, row["context_tokens"], flush=True)


if __name__ == "__main__":
    main()
