"""Run in the offline Spark container with the pinned processor on PYTHONPATH."""
import base64
import json
import sys
import time

import numpy as np
import torch

from processing_realtime_venus_omni import RealtimeVenusOmniAudioProcessor, StreamingMelProcessorExact
from venus_mel import RollingMel


def processor():
    return StreamingMelProcessorExact(RealtimeVenusOmniAudioProcessor(), chunk_ms=100,
                                      first_chunk_ms=135, cnn_redundancy_ms=20,
                                      enable_sliding_window=True)


def check(name, samples):
    native, incremental = processor(), processor()
    incremental._extract_full = RollingMel(incremental)
    costs = []
    error = slides = offset = 0
    for i in range(len(samples)//1600):
        size = native.get_chunk_size()
        raw = samples[offset:offset+size]
        offset += size
        start = time.monotonic()
        expected, info = native.process(raw)
        middle = time.monotonic()
        actual, meta = incremental.process(raw)
        end = time.monotonic()
        if info != meta:
            raise ValueError("Streaming state mismatch")
        if i >= 200:
            costs.append(((middle-start)*1000, (end-middle)*1000))
        slides = max(slides, meta["base_T"]//1000)
        error = max(error, (expected-actual).abs().max().item())
        torch.testing.assert_close(actual, expected, rtol=0, atol=2e-6)
    assert slides >= 2
    print(json.dumps(dict(test=name, frames=i+1, slides=slides, max_error=error,
                          p50_p95_ms=np.percentile(costs, [50,95], axis=0).round(4).tolist())))


if __name__ == "__main__":
    torch.set_num_threads(4)
    with open(sys.argv[1]) as source:
        pcm = b"".join(base64.b64decode(m["audio"]) for m in map(json.loads, source)
                       if m["profile"] == "default")
    audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32)/32768
    check("speech", np.pad(audio, (480, 0)))
    noise = np.random.default_rng(42).standard_normal(len(audio)+480).astype(np.float32)*1e-5
    noise[16000:32000] = 0
    noise[[0, 79999, 160000, 320000, 479999, 480001]] = 1
    check("impulses", noise)
