"""Paced Mac-to-Spark replay. No microphone or display permissions."""
import argparse
import base64
import json
import os
import time
from pathlib import Path

from realtime.link import OBSERVATION, connect


def replay(link, directory, seconds, profile, output, motion=True, interrupt=False):
    media = [json.loads(row) for row in (directory/"media.jsonl").read_text().splitlines()][:seconds]
    images = (directory/"screens.txt").read_text().splitlines()
    if len(media) != seconds or (motion and seconds*5 > len(images)):
        raise ValueError("Missing test material")
    png = [base64.b64decode(image) for image in images]
    pcm = b"".join(base64.b64decode(row["audio"]) for row in media)
    if len(pcm) != seconds*32000:
        raise ValueError("Expected 16 kHz PCM")
    if interrupt:
        # Inject sustained energy during each profile's first expected decode.
        cut = 365 if profile == "responsive" else 459
        pcm = pcm[:cut*640] + b"\x08\x05"*320*(500-cut)
    link.start(profile)
    start = time.monotonic()
    received = 0
    rows = []
    revoked = False
    preview = None

    def drain():
        nonlocal received, revoked, preview
        reply = link.read_update()
        if reply.get("partial"):
            if preview is None and reply["text"].strip():
                preview = round((time.monotonic()-start)*1000, 2)
            return
        reply["first_preview_ms"], preview = preview, None
        received += 1
        if reply.get("revoked"):
            if reply["text"] or reply["end"]:
                raise RuntimeError("Revoked output escaped")
            revoked |= not interrupt or cut//5-5 <= reply["seq"] <= cut//5
        close = received % (2 if profile == "fast" else 5) == 0 or bool(reply.get("release"))
        if (reply["seq"] != received or reply["unit_closed"] != close
                or reply["audio_tokens"] != 1 or
                (reply["unit_closed"] and reply["committed_frame"] != reply["frame"])):
            raise ValueError("Missing or misaligned media")
        reply["arrival_ms"] = round((time.monotonic()-start)*1000, 2)
        rows.append(reply)
        print(json.dumps(reply), file=output, flush=True)
        if reply["text"] or reply["end"]:
            print(profile, reply["seq"], repr(reply["text"]), reply["end"], reply["arrival_ms"], flush=True)

    for i in range(50*seconds):
        if i%10 == 0:
            link.video(png[i//10] if motion else base64.b64decode(media[0 if interrupt else i//50]["image"]))
        while link.pending and link.available():
            drain()
        time.sleep(max(0,start+(i+1)*.02-time.monotonic()))
        link.sample(pcm[i*640:(i+1)*640])
    while link.pending:
        drain()
    if received != 10*seconds:
        raise ValueError("Incomplete audio")
    if motion and seconds==16:
        from lab.native_report import motion as score_motion
        print(json.dumps(score_motion(media, dict(rows=rows, profile=profile))))
    if interrupt:
        link.start("studio")
        link.video(base64.b64decode(media[0]["image"]))
        for _ in range(25):
            link.sample(bytes(640))
        rows = [link.result() for _ in range(5)]
        if any(r["text"] or r["end"] for r in rows) or rows[-1]["context_tokens"] != 183:
            raise RuntimeError("Unexpected context after reset")
        if not revoked:
            raise RuntimeError("The synthetic onset missed the active generation")
        print("Revocation and clean reset verified")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("output", type=Path)
    profiles = parser.add_mutually_exclusive_group()
    profiles.add_argument("--studio", action="store_true")
    profiles.add_argument("--profile", choices=("live", *OBSERVATION), default="live")
    parser.add_argument("--source-images", action="store_true", help="use one source image per second")
    parser.add_argument("--seconds", type=int, default=16)
    parser.add_argument("--interrupt", action="store_true", help="probe rollback and session reset")
    args = parser.parse_args()
    if args.interrupt:
        if args.studio or args.profile not in ("live", "responsive"):
            parser.error("--interrupt requires live or responsive")
        args.seconds = 10
        args.source_images = True
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    os.environ["QWENDIVE_NATIVE"] = "1"
    start = time.monotonic()
    with args.output.open("x") as output, connect() as link:
        print(link.info["model"], round(time.monotonic()-start, 2), "s to load", flush=True)
        replay(link, args.directory, args.seconds, "studio" if args.studio else args.profile, output, not args.source_images, args.interrupt)


if __name__ == "__main__":
    main()
