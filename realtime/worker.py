"""BF16 Venus loader and single-unit reference inference."""
import base64
import io
import time

import numpy as np
from PIL import Image
import torch
from transformers import AutoConfig, AutoModel


def load(path):
    cfg = AutoConfig.from_pretrained(path, trust_remote_code=True, init_tts=False)
    cfg.init_tts = False
    options = dict(trust_remote_code=True, torch_dtype=torch.bfloat16, attn_implementation="sdpa")
    model = AutoModel.from_pretrained(path, config=cfg, **options)
    model.eval().cuda()
    # This pinned wrapper unconditionally initializes the vocoder even for text-only output.
    model.init_tts = lambda **kwargs: None
    model.prepare_processor()
    return model


def audio(encoded):
    return np.frombuffer(base64.b64decode(encoded, validate=True), dtype="<i2").astype(np.float32) / 32768


def image(encoded):
    return Image.open(io.BytesIO(base64.b64decode(encoded, validate=True)), formats=["PNG"]).convert("RGB")


def elapsed(start):
    torch.cuda.synchronize()
    return round(1000 * (time.monotonic() - start), 2)


class Worker:
    def __init__(self, model):
        self.model = model
        self.duplex = None

    def request(self, data):
        op = data["op"]
        samples = audio(data["pcm"])
        if op != "unit" or self.duplex is None:
            raise ValueError("Start a stream first")
        if len(samples) != self.duplex.CHUNK_MS * 16:
            raise ValueError("Wrong audio duration")
        frame = image(data["png"])
        start = time.monotonic()
        result = self.duplex.streaming_prefill(audio_waveform=samples, frame_list=[frame],
                                               max_slice_nums=1, batch_vision_feed=True)
        if not result["success"]:
            raise RuntimeError(result["reason"])
        prefill = elapsed(start)
        counts = {"audio": 0, "img": 0}
        for token in self.duplex._current_unit_prefill_tokens:
            if isinstance(token, tuple):
                counts[token[0]] += token[1]
        result = self.duplex.streaming_generate(decode_mode="greedy", max_new_speak_tokens_per_chunk=20)
        total = elapsed(start)
        return dict(text=result["text"], listen=result["is_listen"], end=result["end_of_turn"],
                    audio_tokens=counts["audio"], image_tokens=counts["img"],
                    output_tokens=result["n_tokens"], prefill_ms=prefill,
                    decode_ms=round(total - prefill, 2), gpu_wall_ms=total)
