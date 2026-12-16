"""Feed synchronized Italian speech and local WebKit screenshots to MiniCPM-o."""
import argparse
from array import array
import base64
import json
import math
import os
import queue
import secrets
import select
import subprocess
import time
import wave
from collections import deque
from concurrent.futures import ThreadPoolExecutor, wait
from contextlib import contextmanager, nullcontext, suppress
from pathlib import Path

from lab.invoice_check import Case, FIXTURE, evaluate
from lab.visual_agent import parse_action
from lab.web_check import ROOT, pixels, webkit

PERIODS = (1000, 500, 250)
# The text and expected states stay on the Mac. The worker receives only audio and pixels.
SCENES = {
    "idle": ((), Case("")),
    "status": (((500, "Mostrami solo le fatture scadute."),), Case("", status="Scaduta")),
    "combined": (((500, "Mostrami solo le fatture scadute di marzo."),),
                 Case("", status="Scaduta", month="2026-03")),
    "correction": (((500, "Mostrami le fatture da pagare per marzo."), (200, "Anzi no, quelle pagate.")),
                   Case("", status="Pagata", month="2026-03")),
    "cancel": (((500, "Mostrami le fatture da pagare per marzo."), (100, "Fermati, annulla tutto.")),
               Case("")),
    "memory": (((500, "Mostrami le fatture di marzo."), (3000, "Solo quelle scadute.")),
               Case("", status="Scaduta", month="2026-03")),
}
BYTES_MS = 32  # 16 kHz, mono, signed 16-bit


def encoded(data):
    return base64.b64encode(data).decode("ascii")


def load_wav(path):
    with wave.open(str(path), "rb") as audio:
        if audio.getparams()[:3] != (1, 2, 16000) or audio.getcomptype() != "NONE":
            raise ValueError("Expected uncompressed mono PCM16 WAV at 16000 Hz")
        if not 0 < audio.getnframes() <= 60 * 16000:
            raise ValueError("Audio must be between 0 and 60 seconds")
        data = audio.readframes(audio.getnframes())
        if len(data) != 2 * audio.getnframes():
            raise ValueError("Truncated WAV")
        return data


def clips(output, scenes, previous=None):
    data = {}
    existing = {}
    if previous:
        report = json.loads((previous / "summary.json").read_text())
        existing = {row["reference"]: previous / f"clip-{i}.wav"
                    for i, row in enumerate(report["recognition"])}
    for scene in scenes:
        for _, text in SCENES[scene][0]:
            if text not in data:
                path = output / f"clip-{len(data)}.wav"
                if previous:
                    path.write_bytes(existing[text].read_bytes())
                else:
                    subprocess.run(["say", "-v", "Alice", "-r", "160", "-o", str(path),
                                    "--file-format=WAVE", "--data-format=LEI16@16000", text], check=True)
                data[text] = load_wav(path)
    return data


def timeline(utterances, sounds):
    pcm = bytearray()
    turns = []
    for gap, text in utterances:
        pcm.extend(bytes(gap * BYTES_MS))
        start = len(pcm) / BYTES_MS
        pcm.extend(sounds[text])
        turns.append(dict(start_ms=start, end_ms=len(pcm) / BYTES_MS, text=text))
    pcm.extend(bytes((6000 if turns else 4000) * BYTES_MS))
    # Keep exactly the same total duration for all cadences.
    pcm.extend(bytes(-len(pcm) % (1000 * BYTES_MS)))
    return bytes(pcm), turns


def word_errors(reference, hypothesis):
    def words(text):
        return "".join(c if c.isalnum() else " " for c in text.lower()).split()
    target, actual = words(reference), words(hypothesis)
    costs = list(range(len(actual) + 1))
    for i, word in enumerate(target, 1):
        row = [i]
        for j, candidate in enumerate(actual, 1):
            row.append(min(row[-1] + 1, costs[j] + 1, costs[j-1] + (word != candidate)))
        costs = row
    return costs[-1], len(target)


@contextmanager
def worker(args):
    command = ["ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=10", "-oServerAliveInterval=20",
               "-oServerAliveCountMax=3", "--", args.host, "bash qwendive-omni/work/run.sh"]
    if args.smoke:
        command.append("--smoke")
    with (args.output / "worker.log").open("xb") as log, subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log) as proc:
        def receive(timeout):
            deadline = time.monotonic() + timeout
            data = bytearray()
            while time.monotonic() < deadline:
                if not select.select([proc.stdout], [], [], max(0, deadline - time.monotonic()))[0]:
                    break
                chunk = os.read(proc.stdout.fileno(), 65536)
                if not chunk:
                    raise RuntimeError(f"Worker offline. See {log.name}")
                data.extend(chunk)
                while b"\n" in data:
                    line, _, data = data.partition(b"\n")
                    if line.startswith(b"{"):
                        reply = json.loads(line)
                        if "error" in reply:
                            raise RuntimeError(f"{reply['error']} (see {log.name})")
                        return reply
                    log.write(line + b"\n")
            raise TimeoutError("MiniCPM-o response timeout")

        def request(**data):
            proc.stdin.write(json.dumps(data).encode() + b"\n")
            proc.stdin.flush()
            return receive(90)

        try:
            ready = receive(240)
            if not ready.get("ready") or ready.get("smoke") != args.smoke:
                raise RuntimeError("Unexpected MiniCPM-o worker")
            print(ready, flush=True)
            yield request
        finally:
            with suppress(BrokenPipeError):
                proc.stdin.close()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()


@contextmanager
def microphone(ms, seconds):
    import sounddevice as sd
    blocks = queue.Queue()
    count = seconds * 1000 // ms

    seen = 0

    def callback(data, frames, timing, status):
        nonlocal seen
        seen += 1
        blocks.put(None if status or frames != ms * 16 else bytes(data))
        if seen >= count:
            raise sd.CallbackStop

    with sd.RawInputStream(samplerate=16000, blocksize=ms * 16, channels=1,
                           dtype="int16", callback=callback):
        print(f"Microfono attivo per {seconds} s · audio e finestra di prova alla Spark", flush=True)
        yield blocks


def apply(browser, frame, reply, execute, superseded=False, finished=False):
    if reply["listen"]:
        return "listen"
    if not reply["end"]:
        return "partial"
    try:
        kind, x, y = parse_action(reply["text"])
    except ValueError:
        return "invalid"
    if superseded:
        return "interrupted"
    if kind != "C":
        return kind
    if finished:
        return "after_finish"
    if not execute:
        return "preview"
    if pixels(browser.png()) != pixels(frame):
        return "stale"
    w, h = browser.size()
    browser.click(min(w - 1, w * x // 1000), min(h - 1, h * y // 1000))
    return "click"


def stream(browser, request, args, ms, pcm, trace, *, observe=None):
    size = BYTES_MS * ms
    count = args.seconds * 1000 // ms if args.mic else math.ceil(len(pcm) / size)
    rows = []
    pending = deque()
    latest_sound = 0
    finished = False

    def infer(frame, block):
        sent = time.monotonic()
        reply = (request(block, frame) if observe is not None else
                 request(op="unit", png=encoded(frame), pcm=encoded(block)))
        return reply, sent, time.monotonic()

    def finish():
        nonlocal finished
        future, frame, index, captured, depth = pending.popleft()
        reply, sent, received = future.result()
        armed = not args.mic or latest_sound > 0
        if observe is not None:
            observe(index, reply)
            outcome = "listen" if reply["listen"] else "caption"
        else:
            outcome = apply(browser, frame, reply, args.execute and armed, index < latest_sound, finished)
        if outcome == "F":
            finished = True
        row = dict(unit=index, scheduled_ms=index*ms, captured_ms=round((captured-start)*1000),
                   queue_ms=round((sent-captured)*1000), pending=depth,
                   request_ms=round((received-sent)*1000), outcome=outcome,
                   result_ms=round((time.monotonic()-start)*1000), **reply)
        trace.write(json.dumps(row, ensure_ascii=False) + "\n")
        trace.flush()
        rows.append(row)
        if observe is None and outcome != "listen":
            print(f"  {row['result_ms']} ms · {outcome} · {reply['text']!r}", flush=True)

    source = microphone(ms, args.seconds) if args.mic else nullcontext()
    with ThreadPoolExecutor(1) as pool, source as mic:
        start = time.monotonic()
        try:
            for index in range(1, count+1):
                deadline = start + index*ms/1000
                while pending:
                    delay = max(0, deadline - time.monotonic())
                    if not wait([pending[0][0]], timeout=delay).done:
                        break
                    finish()
                if mic is None:
                    time.sleep(max(0, deadline - time.monotonic()))
                    block = pcm[(index-1)*size:index*size].ljust(size, b"\0")
                else:
                    block = mic.get(timeout=3)
                    if block is None:
                        raise RuntimeError("Microphone overrun")
                # Energy is used only to invalidate pending actions, never to infer intent.
                if max(map(abs, array("h", block))) >= 800:
                    latest_sound = index
                    finished = False
                if args.mic and len(pending) * ms >= 8000:
                    raise RuntimeError("More than 8 s behind real time")
                frame = browser.png()
                captured = time.monotonic()
                pending.append((pool.submit(infer, frame, block), frame, index, captured, len(pending)))
            while pending:
                finish()
        finally:
            for future, *_ in pending:
                future.cancel()
    return rows


def summarize(rows, ms):
    def percentiles(values):
        values = sorted(values)
        return {key: values[math.ceil(q*len(values))-1] for key, q in (("p50", .5), ("p95", .95))}
    return dict(units=len(rows), audio_tokens=sum(r["audio_tokens"] for r in rows),
                text_units=sum(bool(r["text"].strip()) for r in rows),
                audio_tokens_s=round(sum(r["audio_tokens"] for r in rows)*1000/(ms*len(rows)), 2),
                request_ms=percentiles([r["request_ms"] for r in rows]),
                queue_ms=percentiles([r["queue_ms"] for r in rows]),
                lag_ms=percentiles([r["result_ms"]-r["scheduled_ms"] for r in rows]),
                late=sum(r["result_ms"]-r["scheduled_ms"] > ms for r in rows),
                outcomes={k: sum(r["outcome"] == k for r in rows) for k in sorted({r["outcome"] for r in rows})})


def trial(args, request, name, ms, pcm, turns):
    output = args.output / f"{name}-{ms}"
    output.mkdir()
    print(f"{name} · {ms} ms", flush=True)
    setup = request(op="start", ms=ms, grammar=args.grammar)
    if setup["period"] != ms:
        raise RuntimeError("Unexpected model cadence")
    url = f"{FIXTURE}?seed={args.seed}&run={secrets.token_hex(16)}"
    with webkit(url, 1120, 740) as browser:
        before = browser.state()
        with (output / "trace.jsonl").open("x") as trace:
            rows = stream(browser, request, args, ms, pcm, trace)
        time.sleep(.25)
        end = browser.state()
        (output / "final.png").write_bytes(browser.png())
        browser.reload()
        after = browser.state()
    score = None
    if name in SCENES and args.execute:
        expected = SCENES[name][1]
        score = (not end["editing"] and not end["menu"] and evaluate(expected, before, end)
                 and evaluate(expected, before, after))
        if name in ("idle", "cancel"):
            score = score and not any(r["outcome"] in ("click", "stale") for r in rows)
    decisions = [r for r in rows if r["outcome"] in ("click", "B", "F", "invalid", "preview")]
    completed = bool(decisions and decisions[-1]["outcome"] == "F"
                     and (not turns or decisions[-1]["scheduled_ms"] >= turns[-1]["end_ms"]))
    result = dict(name=name, ms=ms, **setup, **summarize(rows, ms), state_ok=score,
                  silent_ok=all(r["listen"] or r["outcome"] == "W" for r in rows) if name == "idle" else None,
                  model_completed=completed, filters=end["filters"], changes=end["changes"],
                  menu=end["menu"], editing=end["editing"], turns=turns)
    print(f"  stato={score} · F={completed} · {result['outcomes']} · {result['filters']}", flush=True)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--suite", action="store_true")
    source.add_argument("--mic", action="store_true")
    source.add_argument("--wav", type=Path)
    parser.add_argument("--scene", action="append", choices=SCENES)
    parser.add_argument("--clips-from", type=Path, help="Reuse a previous suite's exact synthetic WAVs")
    parser.add_argument("--period", type=int, choices=PERIODS)
    parser.add_argument("--seconds", type=int, default=20)
    parser.add_argument("--execute", action="store_true", help="Allow clicks inside the isolated demo only")
    parser.add_argument("--grammar", action="store_true", help="Restrict the duplex decoder to action tokens")
    parser.add_argument("--seed", type=int, default=73)
    parser.add_argument("--host", default=os.environ.get("OMNI_HOST", "qwendive-spark"))
    parser.add_argument("--output", type=Path, default=ROOT / "results/web" / ("omni-"+secrets.token_hex(5)))
    parser.add_argument("--smoke", action="store_true", help="Random weights, no actions or accuracy metrics")
    args = parser.parse_args(argv)
    if args.smoke and (args.execute or args.mic):
        parser.error("--smoke cannot execute actions or use the microphone")
    if (args.scene or args.clips_from) and not args.suite:
        parser.error("--scene and --clips-from require --suite")
    if not 1 <= args.seconds <= 60:
        parser.error("--seconds must be 1..60")
    args.output.mkdir(parents=True)
    print(args.output, flush=True)
    if args.suite:
        scenes = list(dict.fromkeys(args.scene or SCENES))
        sounds = clips(args.output, scenes, args.clips_from)
        trials = {name: timeline(SCENES[name][0], sounds) for name in scenes}
    else:
        sounds = {}
        trials = {"mic": (None, [])} if args.mic else {"wav": (load_wav(args.wav)+bytes(6000*BYTES_MS), [])}
    periods = [args.period] if args.period else PERIODS if args.suite else [1000]
    summary = dict(smoke=args.smoke, execute=args.execute, grammar=args.grammar,
                   seed=args.seed, recognition=[], intents={}, trials=[])
    try:
        with worker(args) as request:
            for text, sound in sounds.items():
                answer = request(op="transcribe", pcm=encoded(sound))
                errors, words = word_errors(text, answer["text"])
                if not args.smoke:
                    summary["recognition"].append(dict(reference=text, errors=errors, words=words, **answer))
                    print(f"{text} → {answer['text']!r}", flush=True)
            # Independent whole-utterance controls, never fed back to the streaming model.
            if sounds:
                url = f"{FIXTURE}?seed={args.seed}&run={secrets.token_hex(16)}"
                with webkit(url, 1120, 740) as browser:
                    first = encoded(browser.png())
                for name, (pcm, turns) in trials.items():
                    if turns:
                        speech = pcm[:round(turns[-1]["end_ms"] * BYTES_MS)]
                        reply = request(op="intent", png=first, pcm=encoded(speech))
                        if not args.smoke:
                            summary["intents"][name] = reply
                            print(f"{name} · {reply['text']!r}", flush=True)
            for ms in periods:
                for name, (pcm, turns) in trials.items():
                    result = trial(args, request, name, ms, pcm, turns)
                    summary["trials"].append(result)
                    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))
    finally:
        (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
