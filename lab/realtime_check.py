"""English multi-turn replay against the same socket as the desktop client."""
import argparse
import base64
import hashlib
import io
import json
import subprocess
import tempfile
import time
import wave
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from realtime.link import connect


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


def frame(names, tick=None):
    image = Image.new("RGB", (880, 560), "#f6f7f4")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Bold.ttf", 35)
    draw.text((40, 35), "Customer accounts", "#142d37", font)
    for i, name in enumerate(names):
        y = 124+i*100
        draw.rectangle((30,y,850,y+88),"white")
        draw.text((50,y+25),name,"#142d37",font)
        draw.text((650,y+25),"Review","#076458",font)
    if tick is not None:
        draw.text((650, 36), f"{tick//60:02}:{tick%60:02}", "#526573", font)
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return buf.getvalue()


QUESTIONS = [
    ("What's the first customer's name? Just say the name.", "Olivia Green"),
    ("And who is the last customer?", "Maya Reed"),
    ("Now read the first name on the new list.", "Sarah White"),
    ("Read the second customer's full name.", "Oliver Clark"),
]


def in_order(names, words):
    tail = words.lower()
    for name in names:
        _, found, tail = tail.partition(name.lower())
        if not found:
            return False
    return True


def utterance(question, path, tail, voice="Samantha"):
    subprocess.run(["say", "-v", voice, "-r", "160", "-o", str(path),
                    "--file-format=WAVE", "--data-format=LEI16@16000", question], check=True)
    pcm = bytes(16000) + load_wav(path) + bytes(tail*32000)
    return pcm + bytes(-len(pcm)%32000)


def profile_fixture(path):
    with tempfile.TemporaryDirectory() as tmp:
        pcm = utterance(QUESTIONS[0][0], Path(tmp)/"s.wav", 2)
    image = frame(["Olivia Green", "Henry Cole", "Maya Reed"])
    chunks = [base64.b64encode(pcm[i:i+32000]).decode() for i in range(0,len(pcm),32000)]
    with path.open("x") as output:
        json.dump([chunks, base64.b64encode(image).decode()], output)


def run(rounds, pause, profile="default", tail=6, raw=False, trace=None, motion=False, describe=False):
    lists = [["Olivia Green","Henry Cole","Maya Reed"], ["Sarah White","Oliver Clark","Lee Brown"]]
    images = [frame(names) for names in lists]
    tick = 0
    with connect() as link, tempfile.TemporaryDirectory() as tmp:
        print(link.info, flush=True)
        link.start(profile, adaptive=not raw)
        assert link.rate == 16000 and 1000 % link.block_ms == 0
        size = link.block_ms * 32
        passed = 0
        for i in range(rounds):
            question, expected = QUESTIONS[i%4]
            index = (i%4)//2
            if describe:
                question = "Read all three customers' full names in order, from top to bottom."
            pcm = utterance(question, Path(tmp)/f"{i}.wav", tail)
            if i: pcm = bytes(pause*32000)+pcm
            words = ""
            for off in range(0,len(pcm),size):
                tick += 1
                png = frame(lists[index], tick) if motion else images[index]
                audio = pcm[off:off+size]
                started = time.monotonic()
                r = link.push(audio, png)
                ms = round(1000*(time.monotonic()-started), 2)
                if trace:
                    digest = hashlib.sha256(audio + png).hexdigest()
                    trace.write(json.dumps(dict(r, turn=i+1, ms=ms, block_ms=link.block_ms, input_sha256=digest))+"\n")
                    trace.flush()
                words += r["text"]
                print(json.dumps([r['seq'],round(ms),r['listen'],
                                  r['end'],r["text"],r["audio_tokens"],r["image_tokens"], r["held"]]),flush=True)
            targets = lists[index] if describe else [expected]
            hit = in_order(targets, words)
            expected = ", ".join(targets)
            passed += hit
            print("Turn",i+1,expected,hit,repr(words),flush=True)
        print("Correct",passed,"/",rounds)
        return int(passed != rounds)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds",type=int,default=4)
    parser.add_argument("--pause",type=int,default=0)
    parser.add_argument("--profile", default="default")
    parser.add_argument("--tail", type=int, default=6)
    parser.add_argument("--raw", action="store_true")
    parser.add_argument("--trace", type=argparse.FileType("x"), help="New synthetic replay JSONL")
    parser.add_argument("--motion", action="store_true", help="Change the on-screen clock every block")
    parser.add_argument("--describe", action="store_true", help="Ask for all three full names in order")
    parser.add_argument("--profile-fixture", type=Path, help="Only generate the GPU profiler input")
    args = vars(parser.parse_args())
    fixture = args.pop("profile_fixture")
    if fixture:
        profile_fixture(fixture)
    else:
        raise SystemExit(run(**args))
