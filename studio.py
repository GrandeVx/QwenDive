"""One spoken turn at a time in a local, ephemeral WebKit workspace."""
import argparse
import hashlib
import queue
import secrets
import threading
import time

from desktop import Session, studio_action
from lab.web_check import ROOT, webkit

WIDTH, HEIGHT = 960, 550
PAGE = (ROOT / "fixtures/studio/index.html").as_uri()


def execute(view, command):
    command = studio_action(command)
    if not command:
        return "Invalid action"
    parts = command.split("|", 3)
    if parts[0] in ("CLICK", "POINT", "WRITE"):
        x = min(WIDTH-1, round(int(parts[1])*WIDTH/1000))
        y = min(HEIGHT-1, round(int(parts[2])*HEIGHT/1000))
        view.request(f"POINT {x} {y}")
    if view.request("APPLY " + command) != "OK":
        return "No matching control at this position"
    return {"CLICK":"Clicked", "WRITE":"Field updated", "POINT":"Point indicated",
            "NOTE":"Note pinned", "ERASE":"Note cleared"}[parts[0]]


def dispatch(view, session, event):
    command = event.get("action")
    if "point" in event:
        command = "POINT|%d|%d" % tuple(event["point"])
    if command:
        current = view.png()
        if (hashlib.sha256(current).digest() != event["decision_hash"]
                or event["revision"] != session.activity.revision or session.done.is_set()):
            return "Screen or voice changed. Action discarded."
        message = execute(view, command)
        session.frame = view.png()
        return message
    if event.get("point_missing"):
        return "Incomplete action or changed screen. Please try again."
    return event.get("caption")


def run(view):
    events = queue.Queue()
    session = Session(1, lambda **e: events.put(e), "studio")
    view.request("TITLE QwenDive Studio   /   Connecting to your Spark…")
    view.request("CAPTION Only this page and your voice are shared. Wait for the microphone button.")
    worker = threading.Thread(target=session.run, daemon=True)
    worker.start()
    active = False
    last = ""
    next_frame = 0
    try:
        while True:
            if active and time.monotonic() >= next_frame:
                session.frame = view.png()
                next_frame = time.monotonic() + .2
            try:
                event = events.get(timeout=.05 if active else .25)
            except queue.Empty:
                if session.done.is_set():
                    break
                continue
            if event.get("state") == "error":
                raise RuntimeError(event["message"])
            if event.get("state") == "ready":
                view.request("TITLE QwenDive Studio   /   Microphone off")
                view.request("CAPTION Press Avvia microfono within 40 seconds. Voice and this fictional page go to your Spark. Termina stops sharing.")
                view.request("ARM")
                while not session.done.is_set() and view.request("STARTED") != "YES":
                    time.sleep(.15)
                if session.done.is_set():
                    continue
                session.frame = view.png()
                session.frame_ready.set()
                active = True
            if event.get("state") == "live":
                view.request("CAPTION Try “How many subscribers are there?” or “Pin a note saying call Maya.” One action per request.")
            if event.get("stale") or event.get("revision",session.activity.revision) != session.activity.revision:
                continue
            phase = event.get("phase")
            if phase and phase != last:
                view.request("TITLE Venus   /   Microphone on   ·   " + phase)
                last = phase
            if event.get("onset"):
                view.request("HIDE")
            message = dispatch(view, session, event)
            if message:
                view.request("CAPTION " + " ".join(message.split()))
    finally:
        session.stop()
        worker.join(timeout=3)


def check(view):
    """Fixed test coordinates. No model or microphone access."""
    assert view.size() == (WIDTH, HEIGHT)
    for command in ["POINT|350|410", "WRITE|240|800|Call the photographer",
                    "CLICK|515|800", "NOTE|Plan Monday", "ERASE"]:
        result = execute(view, command)
        print(command, result)
        assert result in {"Point indicated", "Field updated", "Clicked", "Note pinned", "Note cleared"}
        state = view.state()
        if command.startswith("WRITE"):
            assert state["draft"] == "Call the photographer", state
        if command.startswith("CLICK"):
            assert state["tasks"][-1] == "Call the photographer", state
        if command.startswith("NOTE"):
            assert state["note"] == "Plan Monday", state
    assert state["note"] == ""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    try:
        with webkit(f"{PAGE}?seed=0&run={secrets.token_hex(8)}", WIDTH, HEIGHT) as view:
            (check if args.check else run)(view)
    except (BrokenPipeError, EOFError, KeyboardInterrupt):
        if args.check:
            raise
