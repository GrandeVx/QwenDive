"""Paired, synthetic Venus reading and pointing trials. No desktop capture."""
import base64
import io
import json
import sys
import tempfile
from pathlib import Path


def media(path):
    from PIL import Image, ImageDraw, ImageFont
    from lab.realtime_check import utterance

    def font(size):
        return ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial.ttf", size)

    questions = ["How many subscribers does this channel have?",
                 "Please point to the number of subscribers you just read."]
    with tempfile.TemporaryDirectory() as tmp:
        audio = [base64.b64encode(utterance(q, Path(tmp)/f"{i}.wav", 5)).decode() for i,q in enumerate(questions)]
    cases = []
    for value, size, x, y in [(742, 18, 320, 570), (315, 22, 1520, 620), (869, 36, 720, 470)]:
        image = Image.new("RGB", (2560, 1440), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((0, 0, 2560, 275), "#cfe0ee")
        draw.text((x, y-140), "Blue Garden Studio", "#192632", font=font(54))
        draw.text((x, y-58), "@bluegarden", "#536474", font=font(26))
        draw.text((x, y), f"{value} subscribers", "#323f49", font=font(size))
        bounds = draw.textbbox((x,y), str(value), font=font(size))
        draw.text((180, 810), "Home      Videos      Shorts      Live      Posts", "#192632", font=font(30))
        for i, color in enumerate(["#abccaf","#adbecf","#dcccb4"]):
            draw.rounded_rectangle((180+i*760, 910, 890+i*760, 1300), 24, fill=color)
        case = dict(expected=value, size=size, bounds=bounds)
        for width in (1280,2560):
            buf = io.BytesIO()
            image.resize((width,width*9//16), Image.Resampling.LANCZOS).save(buf, "PNG")
            case[str(width)] = base64.b64encode(buf.getvalue()).decode()
        cases.append(case)
    path.write_text(json.dumps(dict(audio=audio,cases=cases)))


def trial(engine, case, width, tiles, audio):
    import torch
    from duplex import Activity
    engine.reset("live")
    stream = engine.stream()
    png = case[str(width)]
    stream.observe(stream.video(png))
    activity = Activity()
    torch.cuda.reset_peak_memory_stats()
    for turn, pcm in enumerate(audio):
        initial_revision = activity.revision
        text = ""
        tokens = 0
        vision_ms = prefill_ms = None
        ends = 0
        for offset in range(0,len(pcm),3200):
            raw = pcm[offset:offset+3200]
            activity.feed(raw)
            close = offset % 16000 == 12800
            detail = close and not tokens and not activity.active and activity.voiced >= 10 and activity.revision > initial_revision
            if detail:
                # A cold measurement at all budgets, including the overview.
                stream.images.clear()
                vision_ms = round(stream.observe(stream.video(png, tiles)), 2)
            result = stream.respond(stream.audio(base64.b64encode(raw)), defer=not close, cancelled=lambda:None)
            if detail:
                tokens = result["image_tokens"]
                prefill_ms = result["prefill_ms"]
            text += result["text"]
            ends += int(result["end"])
        if not tokens:
            raise RuntimeError("Missing visual decision")
        yield dict(width=width, tiles=tiles, tokens=tokens, size=case["size"], expected=case["expected"],
                   bounds=case["bounds"], turn=turn, text=text, ends=ends, phase=result["phase"],
                   vision_ms=vision_ms, prefill_ms=prefill_ms,
                   peak_mib=round(torch.cuda.max_memory_allocated()/2**20))


def run(path):
    from venus import Venus
    data = json.loads(path.read_text())
    audio = [base64.b64decode(a) for a in data["audio"]]
    engine = Venus()
    profiles = [(1280,4),(2560,1),(2560,4),(2560,7),(2560,15)]
    for i,case in enumerate(data["cases"]):
        for width,tiles in profiles[i:]+profiles[:i]:
            for row in trial(engine, case, width, tiles, audio):
                print("DENSITY", json.dumps(row), flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--media":
        media(Path(sys.argv[2]))
    else:
        run(Path(sys.argv[1]))
