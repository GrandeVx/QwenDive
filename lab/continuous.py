"""Continuous Qwen on the Spark with local Parakeet and a sandboxed Mac viewport."""
import argparse
import base64
import hashlib
import io
import json
import os
import secrets
import select
import shlex
import subprocess
import threading
import time
from contextlib import contextmanager, suppress
from pathlib import Path

from PIL import Image

from lab.invoice_check import FIXTURE
from lab.live_voice import Session, microphone, replay
from lab.parakeet import check_model, listen_parakeet
from lab.visual_agent import parse_action, split_intent
from lab.web_check import ROOT, pixels, webkit

HOST = os.getenv("QWENDIVE_SPARK", "qwendive-spark")


class Link:
    def __init__(self, process):
        self.process = process

    def send(self, **event):
        self.process.stdin.write((json.dumps(event) + "\n").encode())
        self.process.stdin.flush()

    def read(self, timeout):
        stream = self.process.stdout
        if not select.select([stream], [], [], timeout)[0]:
            return None
        line = stream.readline()
        if not line:
            raise RuntimeError("Spark session closed")
        return json.loads(line)


@contextmanager
def spark(images, port=8894):
    if port not in (8894, 18894) or not 1 <= images <= 8:
        raise ValueError("Invalid HyperFlare port or window size")
    code = (ROOT / "lab/spark_session.py").read_text()
    command = "python3 -u -c " + shlex.quote(code) + f" {int(images)} {int(port)}"
    with subprocess.Popen(["ssh", "-T", "-o", "BatchMode=yes", "-o", "ConnectTimeout=6", "--", HOST, command],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0) as process:
        try:
            link = Link(process)
            if link.read(12) != {"ready": True}:
                raise RuntimeError("Spark session failed to start")
            yield link
        finally:
            with suppress(BrokenPipeError):
                process.stdin.close()
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                process.kill()


def capture(browser):
    size = browser.size()
    png = browser.png()
    shape, rgba = pixels(png)
    return (size, shape, hashlib.sha256(rgba).hexdigest()), png


def normalized_png(png):
    # Match the coordinate system of the action protocol even for predictions in pixels.
    with Image.open(io.BytesIO(png)) as image, io.BytesIO() as out:
        image.resize((1000, 1000), Image.Resampling.LANCZOS).save(out, "PNG")
        return out.getvalue()


class Controller:
    """One writer for the browser and the Spark. The listener advances revisions independently."""
    def __init__(self, browser, link, session, args):
        self.browser, self.link, self.session, self.args = browser, link, session, args
        self.finals, self.clicks = [], set()
        self.revision = self.serial = self.steps = 0
        self.phase = self.request = self.sent_frame = None
        self.early = False
        self.next_sample = self.next_request = 0
        self.preview = False
        self.candidate = None
        self.proposal = None
        self.dialogue = getattr(args, "dialogue", False)
        self.tasks, self.completed, self.processed = [], None, 0
        self.suspended = []
        self.clarification = None
        self.notes = {}
        self.retry = False
        self.limit = getattr(args, "steps", None) or (48 if self.dialogue else 10)
        self.status, self.title = "In ascolto", None

    def update_title(self):
        if not self.dialogue:
            return
        left = max(0, self.args.seconds - int(time.monotonic()-self.session.start)) if self.args.mic else 0
        clock = f"{left//60}:{left%60:02d}" if self.args.mic else "Replay"
        detail = f"   ·   +{len(self.tasks)-1} in coda" if len(self.tasks) > 1 else ""
        work = self.tasks or self.suspended
        if work:
            detail += f"   ·   {work[0][:70]}"
        title = f"Qwen   ·   {clock}   ·   {self.status}{detail}"
        if self.title != title:
            if self.browser.request("TITLE " + title) != "OK":
                raise RuntimeError("Cannot update session status")
            self.title = title

    def card(self, slot, text="", point=(500, 60)):
        card = dict(id=slot, text=text, point=point)
        if self.browser.request("CARD " + json.dumps(card)) != "OK":
            raise RuntimeError("Cannot update overlay")
        if slot and text:
            self.notes[slot] = card
        elif slot:
            self.notes.pop(slot, None)

    def apply_plan(self, response):
        op = response["operation"]
        speech = self.finals[self.processed:]
        self.processed = len(self.finals)
        if self.clarification and op in ("STOP", "DO", "ADD"):
            self.card(0)
        if op == "STOP":
            self.completed = self.clarification = None
            self.session.log("plan", operation=op, pending=0)
            self.finish("cancelled")
            return
        if op == "ASK":
            if not self.clarification:
                self.clarification = dict(request=speech, context=self.tasks or self.suspended)
            self.clarification["question"] = response["question"]
            self.card(0, response["question"], response.get("point", (500, 60)))
            self.tasks, self.suspended = [], []
        if op in ("NOTE", "MOVE", "ERASE"):
            if self.tasks:
                self.suspended, self.tasks = self.tasks, []
            if op == "NOTE":
                slot = next((i for i in range(1, 5) if i not in self.notes), None)
                if slot:
                    self.card(slot, response["text"], response["point"])
            else:
                slot = response["slot"]
                if op == "MOVE":
                    self.card(slot, self.notes[slot]["text"], response["point"])
                else:
                    self.card(slot)
            self.session.log("plan", operation=op, slot=slot, pending=len(self.suspended),
                             point=response.get("point"), text=response.get("text") if not self.args.mic else None)
            self.phase = None
            self.status = {"NOTE": "Nota aggiunta", "MOVE": "Nota spostata", "ERASE": "Nota rimossa"}[op]
            if not slot:
                self.status = "Quattro note visibili, rimuovine una"
            if self.suspended:
                self.status += " · in pausa, di’ «continua»"
            print(f"Qwen · {self.status}", flush=True)
            return
        if op == "RESUME" and self.suspended:
            self.tasks, self.suspended = self.suspended, []
            self.steps = 0
            self.retry = True
        if op == "DO" or (op == "ADD" and not self.tasks):
            self.tasks.clear()
            self.clicks.clear()
            self.steps = 0
            self.retry = False
        self.tasks.extend(response["goals"])
        if self.tasks:
            self.suspended.clear()
            self.clarification = None
        self.session.log("plan", operation=op, pending=len(self.tasks))
        self.phase = "final" if self.tasks else None
        if self.clarification:
            self.status = self.clarification["question"]
        elif self.suspended:
            self.status = "In pausa, di’ «continua» o correggi"
        elif self.tasks:
            self.status = {"ADD": "Richiesta aggiunta", "DO": "In esecuzione"}.get(op, "Riprendo")
        else:
            self.status = "In ascolto"
        print(f"Qwen · {self.status} · In coda {max(0, len(self.tasks)-1)}", flush=True)
        self.next_request = self.next_sample = 0

    def display(self, point=None):
        if point is not None or self.preview:
            cmd = "POINT %d %d" % point if point is not None else "HIDE"
            if self.browser.request(cmd) != "OK":
                raise RuntimeError("Pointer failed")
            self.preview = point is not None

    def listen(self):
        with self.session.lock:
            if self.session.error:
                raise self.session.error
            while self.session.finals:
                self.finals.append(self.session.finals.popleft()[2])
            event = self.session.latest
        if not event or event[0] == self.revision:
            return
        if self.request:
            self.link.send(cancel=True)
            self.request = None
        self.display()
        if self.phase == "final":
            self.session.log("pause" if self.dialogue else "stop", revision=self.revision, result="interrupted")
        candidate, self.candidate = self.candidate, None
        self.revision, kind, self.text = event
        self.phase = None if kind == "activity" else kind
        if self.dialogue:
            self.status = "Interpreto" if kind == "final" else "In pausa, ascolto" if self.tasks else "In ascolto"
            if kind == "final":
                self.phase = "plan"
        if kind == "activity":
            if getattr(self.args, "prefill", False) and not getattr(self.args, "native", False):
                self.phase = "prefill"
            self.early = False
            if not self.dialogue:
                self.clicks.clear()
                self.steps = 0
        self.next_request = self.next_sample = 0
        if kind == "final" and candidate and not getattr(self.args, "focus", False) and not self.dialogue:
            revision, text, request, response = candidate
            if self.revision == revision + 1 and text == self.text:
                self.request = request
                self.handle(response, reuse=True)

    def observe(self):
        now = time.monotonic()
        if now < self.next_sample or not self.revision:
            return
        frame, png = capture(self.browser)
        self.next_sample = now + .10
        if not self.session.current(self.revision):
            return
        if not self.phase:
            if not self.sent_frame or self.sent_frame == frame:
                return
            self.phase = "screen"
        if self.request and frame == self.request["frame"]:
            if now - self.request["start"] > 30:
                raise TimeoutError("Spark inference stalled")
            return
        if frame == self.sent_frame and now < self.next_request:
            return
        self.display()
        self.candidate = None
        self.serial += 1
        data = dict(id=self.serial, finals=self.finals, ms=round((now-self.session.start)*1000))
        if self.dialogue:
            data.update(focus=True, dialogue=True)
            if self.phase == "plan":
                data["plan"] = dict(previous=self.completed, pending=self.tasks.copy(),
                                    speech=self.finals[self.processed:], notes=list(self.notes.values()))
                if self.suspended:
                    data["plan"]["unfinished"] = self.suspended[0]
                if self.clarification:
                    data["plan"]["clarification"] = self.clarification.copy()
            elif self.phase == "final":
                data["target"] = self.tasks[0]
                data["previous"] = self.completed
                if self.retry:
                    data["retry"] = True
        elif getattr(self.args, "focus", False):
            data["focus"] = True
            if self.phase == "final":
                data["resolve"] = True
                data["trace_goal"] = not self.args.mic
        if getattr(self.args, "incremental", False) or getattr(self.args, "native_text", False):
            data["incremental"] = True
        if self.phase == "partial":
            data["partial"] = self.text
            if getattr(self.args, "native", False):
                data["native"] = True
            if getattr(self.args, "native_text", False):
                data["native_text"] = True
        elif self.phase == "prefill":
            data["prefill"] = True
        if frame != self.sent_frame:
            if self.dialogue:
                png = normalized_png(png)
            data["png"] = base64.b64encode(png).decode()
            self.sent_frame = frame
        self.request = dict(id=self.serial, frame=frame, start=now)
        self.link.send(**data)
        self.session.log("request", revision=self.revision, id=self.serial, phase=self.phase,
                         frame=frame[-1][:16], upload="png" in data)
        self.next_request = float("inf")

    def finish(self, result, reason=None):
        self.session.log("stop", revision=self.revision, result=result, steps=self.steps)
        if self.dialogue:
            self.retry = False
            self.status = reason or {"F": "Obiettivo dichiarato concluso", "B": "Bloccato", "limit": "Limite di passi",
                                     "repeat": "Clic ripetuto, mi fermo", "cancelled": "Annullato",
                                     "timeout": "Tempo scaduto"}.get(result, result)
            if result == "F" and self.tasks:
                self.completed = self.tasks.pop(0)
                if self.tasks:
                    self.status = "Passo successivo"
                    self.clicks.clear()
                    self.steps = 0
                    self.next_request = self.next_sample = 0
                    return
            elif result in ("B", "limit", "repeat") and self.tasks:
                self.suspended, self.tasks = self.tasks, []
                self.completed = None
                self.status += " · di’ «continua» o correggi"
            else:
                self.tasks.clear()
                self.suspended.clear()
            print(f"Qwen · {self.status} · Decisioni {self.steps}", flush=True)
        self.phase = None
        self.display()

    def handle(self, response, reuse=False):
        if "checkpoint" in response:
            self.session.log("checkpoint", **response)
            return
        if "cancelled" in response:
            self.session.log("cancelled", id=response["cancelled"])
            return
        current = self.request
        if response.get("prefill") and (not current or response["id"] != current["id"]):
            self.session.log("prefill", superseded=True, **response)
            return
        if not current or response["id"] != current["id"] or not self.session.current(self.revision):
            self.session.log("stale", id=response["id"])
            return
        self.request = None
        if self.phase == "prefill":
            self.session.log("prefill", revision=self.revision,
                             elapsed_ms=round((time.monotonic()-current["start"])*1000), **response)
            self.phase = None
            return
        if "error" in response:
            if self.phase == "plan":
                self.processed = len(self.finals)
                self.finish("B", "Richiesta non elaborata, riprova")
                return
            raise RuntimeError(response["error"])
        frame, _ = capture(self.browser)
        if frame != current["frame"] or not self.session.current(self.revision):
            self.session.log("stale", id=response["id"])
            self.next_request = self.next_sample = 0
            return
        if self.phase == "plan":
            self.apply_plan(response)
            return
        self.session.log("reuse" if reuse else "prediction", revision=self.revision, phase=self.phase,
                         elapsed_ms=round((time.monotonic()-current["start"])*1000), **response)
        if self.phase == "screen":
            self.phase = None
            return
        action, label = split_intent(response["reply"])
        kind, x, y = parse_action(action)
        partial = self.phase == "partial"
        if not partial and kind != "C":
            self.steps += 1
        if kind == "C":
            point = tuple(min(n-1, n*v//1000) for n, v in zip(frame[0], (x, y)))
            if partial:
                # Require agreement across two successive hypotheses on the same pixels.
                prior = self.proposal
                self.proposal = (self.revision, frame, label, x, y)
                stable = (prior and prior[:3] == (self.revision - 1, frame, label)
                          and max(abs(x-prior[3]), abs(y-prior[4])) <= 10)
                if not self.args.early or self.early or not stable:
                    self.display(point)
                    self.candidate = (self.revision, self.text, current, response)
                    return
            if (frame, point) in self.clicks:
                self.finish("repeat")
                return
            if self.dialogue or getattr(self.args, "focus", False):
                self.status = f"Passo {self.steps+1}/{self.limit}"
                self.update_title()
                self.display(point)
                # Leave the microphone free to revoke this click during the pointer movement.
                if self.session.stop.wait(.17) or not self.session.current(self.revision):
                    return
                if capture(self.browser)[0] != frame:
                    self.display()
                    self.next_request = self.next_sample = 0
                    return
                self.preview = False
            # Serialize the short dispatch with publication of a new speech revision.
            with self.session.lock:
                if not self.session.current(self.revision):
                    return
                self.browser.click(*point)
            if not partial:
                self.steps += 1
            self.early |= partial
            self.clicks.add((frame, point))
            self.session.log("click", id=response["id"], phase=self.phase, point=point)
        elif partial:
            return
        elif kind == "W":
            if self.steps >= self.limit:
                self.finish("limit")
            else:
                self.next_request = time.monotonic() + .2
            return
        self.retry = False
        self.link.send(accept=response["id"])
        if kind in ("F", "B"):
            self.finish(kind, "Posizione incerta, mi fermo" if response.get("point_check") == "blocked" else None)
        elif self.steps >= self.limit:
            self.finish("limit")
        else:
            self.next_sample = time.monotonic() + .09
            self.next_request = float("inf") if partial else 0

    def run(self):
        while not self.session.stop.is_set():
            self.listen()
            self.update_title()
            self.observe()
            response = self.link.read(.02)
            if response:
                self.handle(response)
            with self.session.lock:
                if self.session.done and (not self.session.latest or self.session.latest[0] == self.revision) and not self.phase:
                    break
        if self.session.error:
            raise self.session.error
        if self.dialogue and self.args.mic:
            self.finish("timeout")


def run(args):
    check_model()
    args.output.mkdir(parents=True)
    hotel = getattr(args, "app", "invoices") == "hotel"
    fixture = (ROOT/"fixtures/hotel/index.html").as_uri() if hotel else FIXTURE
    url = f"{fixture}?seed={args.seed}&run={secrets.token_hex(16)}"
    port = 18894 if args.isolated or args.native or getattr(args, "native_text", False) else 8894
    with spark(args.images, port) as link, webkit(url, 1120, 740) as browser:
        session = Session()
        chunks = microphone(args.seconds, session.stop) if args.mic else replay(args.wav, session.stop)
        worker = threading.Thread(target=listen_parakeet, args=(session, chunks, args.mic),
                                  kwargs={"preview_ms": args.preview_ms}, daemon=True)
        worker.start()
        try:
            Controller(browser, link, session, args).run()
        except KeyboardInterrupt:
            session.stop.set()
            session.log("stop", result="keyboard")
            raise
        finally:
            session.stop.set()
            worker.join(timeout=2)
            events = session.events
            if args.mic:
                events = [{k: v for k, v in e.items() if k not in ("text", "reply", "goal")} for e in events]
            (args.output/"events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2))
        end = browser.state()
        browser.reload()
        state = browser.state()
        if hotel:
            report = dict(app="hotel", page=state["page"], filters=state["filters"], matches=len(state["visible"]),
                          changes=state["changes"], open_editor=end["editing"], selected=end["selected"])
        else:
            report = dict(filters=state["filters"], matches=len(state["filteredIds"]), changes=state["changes"],
                          query=state["query"], open_editor=end["editing"], open_menu=end["menu"])
        (args.output/"observed.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(report)
        return events, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--mic", action="store_true")
    source.add_argument("--wav", type=Path)
    parser.add_argument("--seconds", type=int, default=60, choices=range(1,601), metavar="N")
    parser.add_argument("--seed", type=int, default=73)
    parser.add_argument("--images", type=int, choices=range(1,9), default=3)
    parser.add_argument("--preview-ms", type=int, choices=range(160, 2001, 40), default=480,
                        metavar="MS", help="Partial transcription cadence, 160–2000 ms in steps of 40")
    parser.add_argument("--early", action="store_true", help="Allow one fictional click during each utterance")
    parser.add_argument("--prefill", action=argparse.BooleanOptionalAction, default=True,
                        help="Prepare the visual prefix on speech onset")
    parser.add_argument("--isolated", action="store_true", help="Use test server on Spark loopback 18894")
    native = parser.add_mutually_exclusive_group()
    native.add_argument("--native", action="store_true", help="Use patched image server on 18894 instead of advance prefill")
    native.add_argument("--native-text", action="store_true", help="Checkpoint speech during decisions on patched port 18894")
    parser.add_argument("--incremental", action="store_true", help="Checkpoint provisional speech between decisions")
    parser.add_argument("--focus", action="store_true", help="Resolve and retain a corrected goal for every final transcript")
    parser.add_argument("--dialogue", action="store_true", help="Pause on speech and let Qwen update a list of goals")
    parser.add_argument("--steps", type=int, choices=range(1,65), metavar="N", help="Per goal, 48 in dialogue, 10 otherwise")
    parser.add_argument("--app", choices=["invoices", "hotel"], default="invoices")
    parser.add_argument("--output", type=Path, default=ROOT/"results/web"/("continuous-"+secrets.token_hex(5)))
    args = parser.parse_args()
    if args.dialogue and args.early:
        parser.error("--dialogue waits for finalized speech before clicking")
    print("Sessione locale ·", args.output)
    try:
        events, _ = run(args)
    except KeyboardInterrupt:
        print("\nSessione interrotta da tastiera.")
        return 130
    return 0 if any(e["kind"] in ("prediction", "plan") for e in events) else 1


if __name__ == "__main__":
    raise SystemExit(main())
