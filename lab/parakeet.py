"""Local Hex file inference, with cumulative previews and supersedable decisions."""

import json
import shutil
import subprocess
import tempfile
import time
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

MODEL = "parakeet_v3"
RATE = 16000
CLI = shutil.which("hex") or "/Applications/Hex.app/Contents/MacOS/hex"


def check_model():
    if not Path(CLI).is_file():
        raise RuntimeError("Hex CLI missing. See mac/README.md")
    result = subprocess.run([CLI, "model", "list", "--json"], capture_output=True, timeout=10, check=True)
    models = json.loads(result.stdout)["models"]
    if not any(m["id"] == MODEL and m["installed"] for m in models):
        raise RuntimeError("Install Parakeet v3 in Hex before starting")


def transcribe(pcm):
    with tempfile.TemporaryDirectory(prefix="qwendive-") as directory:
        path = Path(directory) / "speech.wav"
        with wave.open(str(path), "wb") as wav:
            wav.setparams((1, 2, RATE, 0, "NONE", "NONE"))
            wav.writeframes(pcm)
        answer = subprocess.run([CLI, "transcribe", "--json", "--language", "it",
                                 "--model", MODEL, str(path)], timeout=15, capture_output=True)
        try:
            result = json.loads(answer.stdout)
        except ValueError:
            raise RuntimeError(f"Invalid Hex response (exit {answer.returncode})") from None
        if not isinstance(result, dict):
            raise RuntimeError("Invalid Hex response")
        # A short preview can cross the energy threshold without containing speech.
        if answer.returncode == 4 and result.get("status") == "error" and result.get("code") == "no-speech":
            return ""
        if answer.returncode:
            raise RuntimeError(f"Hex transcription failed ({answer.returncode})")
        if result.get("status") != "transcript" or not isinstance(result.get("text"), str):
            raise RuntimeError("Invalid Hex transcript")
        return result["text"].strip()


def listen_parakeet(session, chunks, live, recognize=transcribe, *, preview_ms=480):
    """Consume 40 ms blocks without waiting for Hex or Qwen. Keep all finals, latest preview."""
    pending = deque()
    active = None
    samples = bytearray()
    preroll = deque(maxlen=5)
    turn = loud = quiet = last_preview = 0

    def enqueue(final):
        if pending and not pending[-1][1]:
            pending.pop()
        pending.append((turn, final, bytes(samples)))

    def pump(pool, drain=False):
        nonlocal active
        while True:
            if active:
                future, number, final, start = active
                if not drain and not future.done():
                    return
                text = future.result()
                active = None
                if session.stop.is_set():
                    return
                session.log("stt" if text else "stt_empty", utterance=number, final=final,
                            latency_ms=round((time.monotonic()-start)*1000))
                if final:
                    # An older complete instruction still informs a correction. Atomically
                    # revoke its revision before the executor can see it as actionable.
                    with session.lock:
                        if text:
                            session.publish("final", text)
                        if not text or number != turn:
                            session.publish("activity")
                elif number == turn and samples and text:
                    session.publish("partial", text)
            if not pending or session.stop.is_set():
                return
            number, final, pcm = pending.popleft()
            active = (pool.submit(recognize, pcm), number, final, time.monotonic())
            if not drain:
                return

    pool = ThreadPoolExecutor(1)
    try:
        for data in chunks:
            if session.stop.is_set():
                break
            block = memoryview(data).cast("h")
            speech = sum(x*x for x in block) > len(block) * 400**2
            if not samples:
                preroll.append(data)
                loud = loud + 1 if speech else 0
                if loud >= 2:
                    turn += 1
                    session.publish("activity")
                    samples.extend(b"".join(preroll))
                    preroll.clear()
                    loud = quiet = last_preview = 0
            else:
                samples.extend(data)
                quiet = 0 if speech else quiet + 1
                if quiet >= 13:
                    enqueue(True)
                    samples.clear()
                elif len(samples) >= RATE * 2 * 30:
                    raise RuntimeError("No speech pause detected in 30 seconds")
                elif speech and len(samples) - last_preview >= 2 * RATE * preview_ms // 1000:
                    enqueue(False)
                    last_preview = len(samples)
            pump(pool)
        if not live and not session.stop.is_set():
            if samples:
                enqueue(True)
                samples.clear()
            pump(pool, drain=True)
    except Exception as error:
        session.error = error
    finally:
        if live or session.error:
            session.stop.set()
        pool.shutdown(wait=False, cancel_futures=True)
        with session.lock:
            session.done = True
            session.lock.notify_all()
