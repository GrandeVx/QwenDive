"""Isolated Venus speech encoder benchmark. No live sessions or microphone."""
import base64
import json
import sys
from contextlib import contextmanager
from time import monotonic

import torch

from venus import Venus


def emit(kind, period, **fields):
    print("TRACE", json.dumps(dict(kind=kind, period=period, **fields)), flush=True)


def start(engine, period):
    # Instance-local override. Only the copy doing speech prefill sees small PCM
    # packets. The history writer below still receives 500 ms at a time.
    engine.periods = dict(engine.periods, split=period)
    engine.reset("split")
    return engine.stream()


@contextmanager
def delayed_pool(model):
    """Expose the single projected state produced by each 20 ms forward."""
    pool = model.audio_avg_pooler
    step = model.config.audio_pool_step
    assert step == 5
    try:
        model.audio_avg_pooler = torch.nn.Identity()
        model.config.audio_pool_step = 1
        yield pool
    finally:
        model.audio_avg_pooler = pool
        model.config.audio_pool_step = step


def encoder(stream, pool):
    if pool is None:
        return stream.audio
    pending = []

    def step(frame):
        start_time = monotonic()
        states, raw, _ = stream.audio(frame)
        assert len(states) == 1
        pending.append(states)
        result = states[:0]
        if len(pending) == 5:
            with torch.cuda.stream(stream.sound):
                result = pool(torch.cat(pending).T.unsqueeze(0))[0].T
                stream.sound.synchronize()
            pending.clear()
        return result, raw, 1000 * (monotonic()-start_time)

    return step


def pieces(raw, period):
    size = 32 * period
    assert len(raw) % size == 0
    for offset in range(0, len(raw), size):
        yield base64.b64encode(raw[offset:offset+size]).decode()


def bench(engine, pcm, period, pool=None):
    stream = start(engine, period)
    frames = list(pieces(pcm, period))
    warm = encoder(stream, pool)
    for frame in frames[:5]:
        warm(frame)
    stream = start(engine, period)
    encode = encoder(stream, pool)
    mel = stream.d.processor._streaming_mel_processor
    original = mel._extract_full
    extraction = []

    def measured():
        t = monotonic()
        result = original()
        extraction.append(1000 * (monotonic() - t))
        return result

    mel._extract_full = measured
    vectors = []
    try:
        for i, frame in enumerate(frames, 1):
            features, _, ms = encode(frame)
            assert len(features) == (i*period//100 - (i-1)*period//100) and len(extraction) == i
            vectors.append(features)
            emit("encoder", period, at=i*period, ms=round(ms, 3),
                 mel=round(extraction[-1], 3), tokens=len(features))
    finally:
        del mel._extract_full
    return torch.cat(vectors).float().cpu()


def replay(engine, media, period, pool=None):
    session = None
    for item in media:
        if item["session"] != session:
            session = item["session"]
            stream = start(engine, period)
            encode = encoder(stream, pool)
            last = None
        if last != item["image"]:
            last = item["image"]
            stream.observe(stream.video(last))
        raw = base64.b64decode(item["audio"])
        assert len(raw) == 32000
        for offset in (0, 16000):
            half = raw[offset:offset+16000]
            parts = [encode(piece) for piece in pieces(half, period)]
            audio = torch.cat([p[0] for p in parts])
            assert len(audio) == 5 and b"".join(p[1] for p in parts) == half
            result = stream.respond((audio, half, sum(p[2] for p in parts)))
            emit("decision", period, turn=item["turn"], digest=item["digest"],
                 offset=offset, text=result["text"], end=result["end"],
                 listen=result["forced_listen"], context=result["context_tokens"])


@torch.inference_mode()
def run(path):
    with open(path) as source:
        media = [row for row in map(json.loads, source) if row["profile"] == "default"]
    pcm = b"".join(base64.b64decode(row["audio"]) for row in media[:36])
    assert len(pcm) == 36 * 32000
    engine = Venus()
    for period in (20, 50, 80):
        try:
            stream = start(engine, period)
            counts = [len(stream.audio(piece)[0]) for piece in pieces(pcm[:period*32*4], period)]
            emit("minimum", period, counts=counts)
        except (RuntimeError, ValueError) as error:
            emit("minimum", period, error=str(error)[:200])
    reference = bench(engine, pcm, 500)
    for period in (100, 200):
        vectors = bench(engine, pcm, period)
        cos = torch.nn.functional.cosine_similarity(vectors, reference)
        emit("similarity", period, cosine=cos.tolist())
    for period in (500, 100):
        replay(engine, media, period)
    with delayed_pool(engine.model) as pool:
        vectors = bench(engine, pcm, 20, pool)
        cos = torch.nn.functional.cosine_similarity(vectors, reference)
        emit("similarity", 20, cosine=cos.tolist())
        replay(engine, media, 20, pool)
    emit("done", 0)


if __name__ == "__main__":
    run(sys.argv[1])
