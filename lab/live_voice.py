"""Feed local streaming speech and current WebKit screenshots to the Spark."""

import argparse
import io
import json
import secrets
import subprocess
import tempfile
import threading
import time
import wave
from collections import deque
from pathlib import Path

from lab.invoice_check import FIXTURE
from lab.visual_agent import next_action, resolve_goal, split_intent
from lab.web_check import ROOT, act, pixels, webkit

RATE = 16000
BLOCK = 640  # 40 ms, 16-bit mono
MODEL = ROOT / ".venv/models/vosk-model-small-it-0.22"


def replay(path, stop):
    with wave.open(str(path) if isinstance(path, Path) else path, "rb") as wav:
        if wav.getparams()[:3] != (1, 2, RATE) or wav.getcomptype() != "NONE":
            raise ValueError("Expected 16 kHz mono PCM16 WAV")
        start = time.monotonic()
        while data := wav.readframes(BLOCK):
            if stop.wait(max(0, start + wav.tell() / RATE - time.monotonic())):
                return
            yield data


def demo():
    """Two Italian commands with the second starting during the first turn."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "commands.wav"
        with wave.open(str(path), "wb") as out:
            out.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
            for status in ("scadute", "pagate"):
                clip = Path(tmp) / f"{status}.wav"
                subprocess.run(["say", "-v", "Alice", "-r", "160", "-o", str(clip),
                                "--file-format=WAVE", "--data-format=LEI16@16000",
                                f"Mostrami solo le fatture {status}."], check=True)
                with wave.open(str(clip)) as wav:
                    out.writeframes(wav.readframes(wav.getnframes()))
                out.writeframes(bytes(RATE * 2 * 13 // 10))
        return io.BytesIO(path.read_bytes())


def microphone(seconds, stop):
    import sounddevice as sd

    with sd.RawInputStream(samplerate=RATE, blocksize=BLOCK, channels=1, dtype="int16") as stream:
        print(f"Microfono attivo per {seconds} s · Ctrl-C per chiudere", flush=True)
        end = time.monotonic() + seconds
        while not stop.is_set() and time.monotonic() < end:
            data, overflow = stream.read(BLOCK)
            if overflow:
                raise RuntimeError("Audio input overflow")
            yield bytes(data)


class Session:
    """Single latest revision shared between the recognizer and the visual loop."""

    def __init__(self):
        self.lock = threading.Condition()
        self.stop = threading.Event()
        self.latest = None
        self.finals = deque()
        self.done = False
        self.error = None
        self.events = []
        self.start = time.monotonic()

    def log(self, kind, **fields):
        with self.lock:
            event = dict(ms=round(1000 * (time.monotonic() - self.start)), kind=kind, **fields)
            self.events.append(event)
            detail = (fields.get("text") or fields.get("reply") or fields.get("result") or "")
            if fields.get("stale"):
                detail += " (superata)"
            print(f"{event['ms']:6} ms · {kind}  {detail}", flush=True)

    def publish(self, kind, text=""):
        with self.lock:
            if self.latest and self.latest[1:] == (kind, text):
                return
            revision = self.latest[0] + 1 if self.latest else 1
            self.latest = (revision, kind, text)
            if kind == "final":
                self.finals.append(self.latest)
            self.log(kind, revision=revision, text=text)
            self.lock.notify_all()

    def current(self, revision):
        with self.lock:
            return not self.stop.is_set() and self.latest[0] == revision

    def wait(self, revision, timeout=None):
        with self.lock:
            changed = self.lock.wait_for(lambda: self.done or self.stop.is_set()
                                         or (self.latest and self.latest[0] != revision), timeout)
            if not changed:
                return revision, "screen", ""
            if self.error:
                raise self.error
            if self.stop.is_set():
                return None
            # A correction can arrive while a preview is in flight. Preserve the
            # intervening final for context, never for execution once superseded.
            if self.finals:
                return self.finals.popleft()
            if self.latest and self.latest[0] != revision:
                return self.latest


def listen(session, recognizer, chunks, live):
    """Audio never waits for a Qwen request. New speech invalidates old decisions."""
    loud = 0
    try:
        for data in chunks:
            if session.stop.is_set():
                break
            # Interrupt a finalized turn before waiting for a recognized word.
            if session.latest and session.latest[1] == "final":
                samples = memoryview(data).cast("h")
                active = sum(x * x for x in samples) > len(samples) * 400**2
                loud = loud + 1 if active else 0
                if loud >= 2:
                    session.publish("activity")
                    loud = 0
            if recognizer.AcceptWaveform(data):
                text = json.loads(recognizer.Result())["text"].strip()
                if text:
                    session.publish("final", text)
                elif session.latest and session.latest[1] == "partial":
                    session.publish("activity")
            else:
                text = json.loads(recognizer.PartialResult())["partial"].strip()
                if text:
                    session.publish("partial", text)
        if not live and not session.stop.is_set():
            text = json.loads(recognizer.FinalResult())["text"].strip()
            if text:
                session.publish("final", text)
    except Exception as error:
        session.error = error
    finally:
        if live or session.error:
            session.stop.set()
        with session.lock:
            session.done = True
            session.lock.notify_all()


def unpack_goal(reply, speech):
    """Only a normalized read-only view may carry criteria across utterances."""
    kind, *items = reply.split("|")
    if not items or not all(item.strip() for item in items) or len(reply.splitlines()) != 1:
        return "", ""
    if kind == "TASK" and len(items) == 1:
        return "", speech
    if kind != "VIEW":
        return "", ""
    subject, *criteria = items
    parts = [subject.strip()]
    seen = set()
    for criterion in criteria:
        key, _, value = criterion.partition("=")
        key, value = key.strip(), value.strip()
        if not key or not value or key.casefold() in seen:
            return "", ""
        seen.add(key.casefold())
        parts.append(f"{key}: {value}")
    goal = " ".join(part[0].upper() + part[1:].rstrip(".") + "." for part in parts)
    return reply, goal


def perceive(browser, args, session):
    revision = 0
    previous = ""
    history = []
    conversation = getattr(args, "conversation", False)
    last_frame = watching = None
    while update := session.wait(revision, .2 if watching else None):
        revision, kind, text = update
        if kind == "activity":
            watching = None
            continue
        if kind in ("partial", "screen"):
            # Predictions made while speaking are always observational.
            png = browser.png()
            if not session.current(revision):
                continue
            if conversation:
                frame = pixels(png)
                if kind == "screen":
                    if last_frame == frame:
                        continue
                    text = watching
                last_frame, watching = frame, text
            session.log("preview_request", revision=revision, trigger=kind)
            context = ("Screen changed. Observe only." if kind == "screen" else
                       "Speech is incomplete. Suggest a next action or wait.")
            if previous:
                context += f" Previous view for follow-ups: {previous}"
            reply = next_action(png, text, [], args.max_edge, intent=True, check_first=True,
                                context=context)
            split_intent(reply)
            session.log("preview", revision=revision, reply=reply, stale=not session.current(revision))
            continue
        # Keep the requested view even if a newer utterance interrupted execution.
        watching = None
        reply = (resolve_goal(previous, text, history=history) if conversation
                 else resolve_goal(previous, text))
        previous, goal = unpack_goal(reply, text)
        record = dict(speech=text, goal=goal)
        history.append(record)
        if not session.current(revision):
            record["outcome"] = "interrupted"
            session.log("stop", revision=revision, result="interrupted", steps=0)
            continue
        if not goal:
            record["outcome"] = "blocked"
            session.log("stop", revision=revision, result="blocked", steps=0)
            continue
        session.log("goal", revision=revision, text=goal)
        trial = argparse.Namespace(**vars(args))
        trial.view_only = conversation and bool(previous)
        trial.criteria = previous.split("|")[2:] if trial.view_only else []
        trial.output = args.output / f"turn-{revision}"
        trial.output.mkdir()
        summary = {}
        session.log("turn", revision=revision)
        with (trial.output / "trace.jsonl").open("x") as trace:
            result = act(browser, trial, goal, trace, summary, current=lambda: session.current(revision))
        record.update(outcome=result, clicks=summary.get("clicks", []))
        session.log("stop", revision=revision, result=result, steps=summary.get("steps", 0))
        if conversation and previous and session.current(revision):
            last_frame = pixels(browser.png())
            watching = goal


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--demo", action="store_true", help="Replay two synthesized commands, no microphone")
    source.add_argument("--wav", type=Path, help="Silent real-time replay of 16 kHz mono PCM16")
    source.add_argument("--mic", action="store_true", help="Enable the microphone for this session")
    parser.add_argument("--seconds", type=int, default=60)
    parser.add_argument("--model", type=Path, default=MODEL)
    parser.add_argument("--stt", choices=("vosk", "parakeet"), default="vosk")
    parser.add_argument("--conversation", action=argparse.BooleanOptionalAction, default=None,
                        help="Include final turns and action outcomes, observe screen changes")
    parser.add_argument("--seed", type=int, default=73)
    parser.add_argument("--output", type=Path)
    parser.set_defaults(intent=True, memory=True, check_first=True, max_edge=1280, steps=12)
    args = parser.parse_args(argv)
    if not 1 <= args.seconds <= 600:
        parser.error("--seconds must be between 1 and 600")
    if args.conversation is None:
        args.conversation = args.stt == "parakeet"
    if args.stt == "vosk" and not args.model.is_dir():
        parser.error("Missing local Vosk model. See mac/README.md")
    if args.output is None:
        args.output = ROOT / "results/web" / ("speech-" + secrets.token_hex(5))
    if args.output.exists():
        parser.error("Choose a new output directory")
    if args.stt == "parakeet":
        from lab.parakeet import check_model, listen_parakeet
        check_model()
    else:
        from vosk import KaldiRecognizer, Model, SetLogLevel
        SetLogLevel(-1)
        recognizer = KaldiRecognizer(Model(str(args.model)), RATE)
    audio = demo() if args.demo else args.wav
    args.output.mkdir(parents=True)
    print(f"Sessione locale · {args.output}", flush=True)
    url = f"{FIXTURE}?seed={args.seed}&run={secrets.token_hex(16)}"
    with webkit(url, 1120, 740) as browser:
        session = Session()
        chunks = microphone(args.seconds, session.stop) if args.mic else replay(audio, session.stop)
        if args.stt == "parakeet":
            worker = threading.Thread(target=listen_parakeet, args=(session, chunks, args.mic), daemon=True)
        else:
            worker = threading.Thread(target=listen, args=(session, recognizer, chunks, args.mic), daemon=True)
        worker.start()
        try:
            perceive(browser, args, session)
        except KeyboardInterrupt:
            print("Sessione interrotta.")
        finally:
            session.stop.set()
            worker.join(timeout=2)
            events = session.events
            if args.mic:
                events = [{k: v for k, v in e.items() if k not in ("text", "reply")} for e in events]
            (args.output / "events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2))
        end = browser.state()
        browser.reload()
        state = browser.state()
        report = dict(stt=args.stt, conversation=args.conversation, filters=state["filters"],
                      matches=len(state["filteredIds"]), changes=state["changes"],
                      open_editor=end["editing"], open_menu=end["menu"])
        (args.output / "observed.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(report)
    return 0 if any(e["kind"] == "turn" for e in session.events) else 1


if __name__ == "__main__":
    raise SystemExit(main())
