"""Probe identical answers followed by topic changes on a fictional video page."""
import argparse
import io
import os
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from lab.realtime_check import utterance
from realtime.link import connect


QUESTIONS = ["How many subscribers? Just say the number."] * 2 + [
    "How many videos? Just say the number.", "What is the channel name?",
]


def page(tick, hotels=False):
    image = Image.new("RGB", (1220, 740), "white")
    draw = ImageDraw.Draw(image)

    def label(x, y, value, size=36, color="black"):
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", size)
        draw.text((x, y), value, font=font, fill=color)

    if hotels:
        brand, search, title = "Travel", "Hotels in Rome", "Hotels in Rome"
        count, detail = "3 hotels found", "Available rooms"
        names = ["Hotel Luna", "Hotel Roma", "Hotel Blu"]
    else:
        brand, search, title = "Video", "Search", "Ocean Studio"
        count, detail = "742 subscribers", "12 videos"
        names = ["Paris", "Rome", "Berlin"]
    label(20, 25, brand, 32, "#cd2141")
    draw.rounded_rectangle((350, 13, 900, 77), 32, fill="#eee")
    label(375, 25, search, 32 if hotels else 28, "#222222" if hotels else "#656565")
    draw.rectangle((45, 105, 1170, 286), fill="#163861")
    label(130, 151, title, 64, "white")
    label(55, 310, title, 46)
    label(55, 380, count, 40)
    label(56, 450, detail)
    for name, x, color in zip(names, [56, 435, 817], ["#ef906a", "#29776e", "#604493"]):
        draw.rectangle((x, 530, x+338, 700), fill=color)
        label(x+20, 566, name, 48, "white")
    label(1080, 26, str(tick), 21)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def check(rows):
    if any(r["voice"] and (r["text"] or r["end"]) for r in rows):
        raise ValueError("Answer during active speech")
    turns = [r for r in rows if r["end"]]
    if len(turns) != 4 or [r["duplicate"] for r in turns] != [False, True, False, False]:
        raise ValueError("Expected one repeated answer in four completed turns")
    onset = next((r["seq"] for r in rows if r["seq"] > turns[1]["seq"] and r["voice"]), None)
    if [r["seq"] for r in rows if r["recovered"]] != [onset]:
        raise ValueError("Expected recovery on the next voice onset")
    answers = []
    text = ""
    for r in rows:
        text += r["text"]
        if r["end"]:
            answers.append(text.strip().rstrip(".").casefold())
            text = ""
    if (answers[:2] != ["742", "742"] or answers[2] not in ("12", "12 videos")
            or answers[3] != "ocean studio" or text):
        raise ValueError(f"Incorrect answers: {answers}, extra text: {text!r}")


def run(link, pcm, images):
    link.start("responsive")
    rows = []
    start = time.monotonic()

    def drain():
        r = link.read_update()
        if r.get("partial"):
            return
        rows.append(r)
        if r["text"] or r["end"] or r["recovered"] or r["loop"]:
            print(r["seq"], repr(r["text"]), "end", r["end"], "duplicate", r["duplicate"],
                  "recovered", r["recovered"], "loop", r["loop"], flush=True)

    for i in range(len(pcm)//640):
        if i%10 == 0:
            link.video(images[i//10 % len(images)])
        while link.pending and link.available():
            drain()
        time.sleep(max(0, start+(i+1)*.02-time.monotonic()))
        link.sample(pcm[i*640:(i+1)*640])
    while link.pending:
        drain()
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--italian", action="store_true", help="Inspect a static page with synthetic Italian questions")
    italian = parser.parse_args().italian
    questions = ["Cosa stavo cercando?", "Cosa c'era sul mio schermo?",
                 "Come si chiama il primo hotel?"] if italian else QUESTIONS
    os.environ["QWENDIVE_NATIVE"] = "1"
    with tempfile.TemporaryDirectory() as tmp:
        audio = b"".join(utterance(q, Path(tmp)/f"{i}.wav", 3, "Alice" if italian else "Samantha")
                         for i, q in enumerate(questions))
    with connect() as engine:
        results = run(engine, audio, [page(0, hotels=True)] if italian else [page(i) for i in range(10)])
    if not italian:
        check(results)
