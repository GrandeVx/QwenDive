"""Read and refer to a real application screenshot. No desktop executor."""
import io
import os
import tempfile
import time
from pathlib import Path

from PIL import Image

from lab.realtime_check import utterance
from realtime.link import connect

QUESTIONS = (
    "What does the button with the check mark under the video say?",
    "Point to that button.",
    "Click it.",
    "Click the Approve button.",
)


def replay(image, pcm, dialogue_ms):
    rows = []
    with connect(dialogue_ms=dialogue_ms) as link:
        link.start("actions")
        link.video(image)
        start = time.monotonic()
        for offset in range(0, len(pcm), 640):
            while link.pending and link.available():
                rows.append(link.result())
            time.sleep(max(0, start+(offset+640)/32000-time.monotonic()))
            link.sample(pcm[offset:offset+640])
        while link.pending:
            rows.append(link.result())
    if len(rows)*3200 != len(pcm):
        raise ValueError("Missing replies")
    for r in rows:
        if r["text"] or r["end"] or r["revoked"]:
            print(r["seq"]/10, repr(r["text"]), r["end"], r["discard"])


if __name__ == "__main__":
    os.environ.update(QWENDIVE_NATIVE="1", QWENDIVE_SYNC="1")
    pcm = bytes(32000)
    with tempfile.TemporaryDirectory() as tmp:
        for question in QUESTIONS:
            clip = utterance(question, Path(tmp)/"prompt.wav", 3)
            pcm += clip + bytes(10*32000-len(clip))
    png = io.BytesIO()
    with Image.open("fixtures/spark-flow/screenshot-flow.png") as screen:
        screen.thumbnail((1280, 800), Image.Resampling.LANCZOS)
        screen.save(png, "PNG")
    print("Control · four requests")
    replay(png.getvalue(), pcm+bytes(3200), 0)
    print("Conversation · first question only")
    replay(png.getvalue(), pcm[:11*32000]+bytes(3200), 1000)
