"""Reproduce the silent second question and score two pointer locations without live capture."""
import contextlib
import io
import json
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from lab.realtime_check import utterance
from lab.stream_check import replay


def screen(count=None, circle=None):
    image = Image.new("RGB", (1280, 720), "white")
    draw = ImageDraw.Draw(image)
    if circle:
        x, y = circle
        draw.ellipse((x-100, y-100, x+100, y+100), fill="red")
        draw.rectangle((1190-x, 630-y, 1370-x, 810-y), fill="blue")
    else:
        def label(y, text, size):
            font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", size)
            draw.text((84, y), text, font=font, fill="#212121")

        draw.rectangle((0, 0, 1280, 180), "#cee1f7")
        label(210, "Blue Garden Studio", 46)
        label(280, "@bluegarden", 20)
        label(330, f"{count} subscribers", 20)
        label(450, "Home     Videos     Shorts     Live     Posts", 22)
        draw.line((84, 500, 1180, 500), "#aaa")
        for i, color in enumerate(["#abccaf", "#adbecf", "#dcccb4"]):
            draw.rounded_rectangle((84+i*374, 525, 434+i*374, 695), 10, fill=color)
    png = io.BytesIO()
    image.save(png, format="PNG")
    return png.getvalue()


def run(cases):
    audio, images, ends = bytearray(), [], []
    with tempfile.TemporaryDirectory() as tmp:
        for i, (question, image) in enumerate(cases):
            pcm = utterance(question, Path(tmp)/f"{i}.wav", 6)
            audio.extend(pcm)
            images.extend([image]*(len(pcm)//6400))
            ends.append(len(audio)//3200)
    with contextlib.redirect_stdout(io.StringIO()):
        data = replay("live", bytes(audio), images)
    for start, end in zip([0]+ends, ends):
        rows = data[start:end]
        yield dict(caption=next((r["caption"] for r in reversed(rows) if "caption" in r), ""),
                   point=next((r["point"] for r in rows if "point" in r), None),
                   ends=sum(r["end"] for r in rows), retries=sum(r["retry"] for r in rows),
                   phase=rows[-1]["phase"], vision=max(r["vision"] for r in rows),
                   peak_delay=max(r["delay"] for r in rows))


if __name__ == "__main__":
    questions = [("What do you see on my screen?", screen(742)),
                 ("How many subscribers does this channel have?", screen(742)),
                 ("How many subscribers do I have now?", screen(315))]
    for expected, result in zip(["Blue Garden", "742", "315"], run(questions)):
        result["match"] = expected in result["caption"] and result["ends"] == 1
        print(json.dumps(result), flush=True)
    for x, y in [(320, 180), (960, 540)]:
        result, = run([("Please point to the center of the red circle on my screen.", screen(circle=(x, y)))])
        point = result["point"]
        result["hit"] = bool(point and (1.28*point[0]-x)**2 + (.72*point[1]-y)**2 <= 100**2)
        print(json.dumps(result), flush=True)
