"""End-to-end Studio test with synthetic English PCM and only the fictional page."""
import os
import queue
import secrets
import sys
import tempfile
import threading
import time
from pathlib import Path

from lab.realtime_check import utterance
from realtime.link import connect
from studio import HEIGHT, PAGE, WIDTH, Session, dispatch, webkit


def run(link, view, pcm):
    events = queue.Queue()
    session = Session(1, lambda **e: events.put(e), "studio")
    link.start("studio")
    receive = link.result

    def trace():
        reply = receive()
        if reply["text"] or reply["end"]:
            print("Synthetic output", reply["seq"], repr(reply["text"]), reply["end"], file=sys.stderr)
        return reply

    link.result = trace
    session.frame = view.png()
    worker = threading.Thread(target=session.consume, args=(link,))
    worker.start()
    start = time.monotonic()
    answers = []
    sent = 0
    total = len(pcm)//3200
    done = 0
    try:
        while done < total:
            if session.fault:
                raise RuntimeError(session.fault)
            now = time.monotonic()
            if now > start + total*.1 + 15:
                raise TimeoutError("Studio response timed out")
            if sent < len(pcm) and now >= start + (sent+640)/32000:
                if sent % 6400 == 0:
                    session.frame = view.png()
                session.audio(pcm[sent:sent+640], 640)
                sent += 640
            try:
                event = events.get(timeout=.003)
            except queue.Empty:
                continue
            done += 1
            if (event["seq"] != done or
                    (event["unit_closed"] and event["committed_frame"] != event["frame"])):
                raise RuntimeError("Misaligned input")
            message = dispatch(view, session, event)
            if message:
                print(done, message, file=sys.stderr)
                view.request("CAPTION " + " ".join(message.split()))
                answers.append(message)
    finally:
        session.done.set()
        worker.join(timeout=3)
    print("Studio", done, "updates", view.state(), file=sys.stderr)
    return any("742" in a for a in answers), view.state().get("note") == "Call Maya"


def main():
    os.environ["QWENDIVE_NATIVE"] = "1"
    with tempfile.TemporaryDirectory() as tmp:
        pcm = utterance("How many subscribers are there? Just the number.", Path(tmp)/"count.wav", 6)
        pcm += utterance("Please pin a note saying Call Maya.", Path(tmp)/"note.wav", 7)
    with connect() as link, webkit(f"{PAGE}?seed=0&run={secrets.token_hex(8)}", WIDTH, HEIGHT) as view:
        count, note = run(link, view, pcm)
        print(f"Correct subscriber count {count}, exact saved note {note}", file=sys.stderr)
        return 0 if count and note else 1


if __name__ == "__main__":
    raise SystemExit(main())
