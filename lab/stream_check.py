"""Wall-clock replay of synthetic screen and audio through the desktop controller."""
import argparse
import base64
import hashlib
import json
import threading
import time
from pathlib import Path
from unittest.mock import patch

from desktop import Session
from lab.precision_check import A, CASES, correct, frame, read
from realtime.duplex import Activity
from realtime.report import timing
from realtime.link import PROGRESSIVE, SPLIT


def replay(profile, audio, images):
    count = len(audio)//(3200 if profile in PROGRESSIVE else 16000)
    rows = []
    started = None
    errors = []

    def emit(**e):
        if e.get("state") == "ready":
            session.frame = images[0]
            session.frame_ready.set()
        if e.get("state") == "error":
            errors.append(e["message"])
        if "seq" in e:
            e["since_start_ms"] = round((time.monotonic()-started)*1000, 2)
            rows.append(e)
            if len(rows) == count:
                session.done.set()

    session = Session(1, emit, profile)

    class Input:
        def __init__(self, callback, blocksize, samplerate, **kwargs):
            if (blocksize, samplerate) != (320, 16000):
                raise ValueError("This replay needs 20 ms frames")
            self.callback = callback

        def __enter__(self):
            def feed():
                nonlocal started
                started = time.monotonic()
                for n in range(len(audio)//640):
                    if session.done.wait(max(0, started+(n+1)*.02-time.monotonic())):
                        return
                    session.frame = images[n//10]
                    self.callback(audio[n*640:(n+1)*640], 320, None, False)
                if not session.done.wait(15):
                    session.fault = "Incomplete replay"
            def run():
                try:
                    feed()
                except Exception as exc:
                    session.fault = str(exc) or type(exc).__name__
            threading.Thread(target=run, daemon=True).start()

        def __exit__(self, *args):
            pass

    with patch("sounddevice.RawInputStream", Input):
        session.run()
    if errors:
        raise RuntimeError(errors[0])
    if [r["seq"] for r in rows] != list(range(1, count+1)):
        raise ValueError("Lost or reordered audio")
    return rows


def conversation(profile, media, folder):
    """Score only captions visible on the Mac at real-time input speed."""
    turns = {}
    rows = []
    for session, (mode, cases) in enumerate(CASES):
        if mode != "default":
            continue
        data = [r for r in media if r["session"] == session]
        if {r["turn"] for r in data} != {case[0] for case in cases}:
            raise ValueError("Incomplete conversation fixture")
        audio, images = bytearray(), []
        for r in data:
            pcm, image = (base64.b64decode(r[key]) for key in ("audio", "image"))
            if len(pcm) != 32000 or hashlib.sha256(pcm+image).hexdigest() != r["digest"]:
                raise ValueError("Invalid conversation fixture")
            audio.extend(pcm)
            images.append(image)
        trial = replay(profile, bytes(audio), [img for img in images for _ in range(5)])
        (folder/f"{profile}-{session}.json").write_text(json.dumps(trial)+"\n")
        if sum(r["audio"] for r in trial) != len(data)*10:
            raise ValueError("Lost audio tokens")
        rows.extend(trial)
        activity = Activity()
        ends = {}
        for i in range(0, len(audio), 640):
            activity.feed(audio[i:i+640])
            if not activity.quiet:
                ends[data[i//32000]["turn"]] = i//32 + 20
        for name, _, _, targets, _ in cases:
            group = [r for r in trial if data[(r["seq"]*r["block_ms"]-1)//1000]["turn"] == name]
            captions = [r for r in group if r.get("caption")]
            text = captions[-1]["caption"] if captions else ""
            count = sum(r["end"] for r in group if not r["stale"])
            first = round(captions[0]["since_start_ms"] - ends[name]) if captions and name in ends else None
            turns[name] = dict(text=text, ends=count, first_ms=first,
                               match=correct(name, text, targets) and count == int(name != "quiet"))
    return dict(turns=turns, matches=sum(t["match"] for t in turns.values()),
                blocks=len(rows), images=sum(r["videos"] for r in rows),
                deferred=sum(r["deferred"] for r in rows), prepared=sum(r["prepared"] for r in rows),
                rewrites=sum(r["refreshed"] for r in rows),
                graph_hits=sum(r.get("graph_hits",0) for r in rows),
                superseded=sum(r.get("superseded",False) for r in rows),
                stops=[r["stop_ms"] for r in rows if "stop_ms" in r],
                tokens=sum(r["audio"] for r in rows), delay_ms=timing([r["delay"] for r in rows]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", type=Path)
    parser.add_argument("outdir", type=Path)
    parser.add_argument("--profile", choices=["duplex", *SPLIT], action="append")
    parser.add_argument("--conversation", action="store_true")
    args = parser.parse_args()
    args.outdir.mkdir()
    if args.conversation:
        for profile in args.profile or ("progressive", "split"):
            if profile == "duplex":
                parser.error("Conversation comparison requires a split profile")
            result = conversation(profile, read(args.media), args.outdir)
            (args.outdir/(profile+".json")).write_text(json.dumps(result, indent=2)+"\n")
            print(profile, result, flush=True)
        raise SystemExit(0)
    packets = read(args.media)[:16]
    audio = b"".join(base64.b64decode(r["audio"]) for r in packets)
    if len(audio) != 16*32000 or any(p["turn"] not in ("quiet","first","followup") for p in packets):
        raise ValueError("Expected the first 16 seconds from precision_check.py")
    images = [frame(A, n) for n in range(80)]
    for profile in args.profile or ("duplex", "split", "split-prefix"):
        rows = replay(profile, audio, images)
        (args.outdir/(profile+".json")).write_text(json.dumps(rows, indent=2)+"\n")
        print(profile, [r["caption"] for r in rows if "caption" in r],
              timing([r["delay"] for r in rows]), flush=True)
