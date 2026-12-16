"""Paced Mac-to-Spark replay. No microphone or display permissions."""
import argparse
import base64
import json
import os
import time
from pathlib import Path

from realtime.link import connect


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
        # The first answer starts near 9 s. Inject sustained energy during decode.
        pcm = pcm[:459*640] + b"\x08\x05"*320*41
    link.start(profile)
    start = time.monotonic()
    received = 0
    revoked = False

    def drain():
        nonlocal received, revoked
        reply = link.result()
        received += 1
        if reply.get("revoked"):
            if reply["text"] or reply["end"]:
                raise RuntimeError("Revoked output escaped")
            revoked = True
        if (reply["seq"] != received or reply["unit_closed"] != (received % 5 == 0)
                or reply["audio_tokens"] != 1 or
                (reply["unit_closed"] and reply["committed_frame"] != reply["frame"])):
            raise ValueError("Missing or misaligned media")
        reply["arrival_ms"] = round((time.monotonic()-start)*1000, 2)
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
    parser.add_argument("--studio", action="store_true")
    parser.add_argument("--source-images", action="store_true", help="use one source image per second")
    parser.add_argument("--seconds", type=int, default=16)
    parser.add_argument("--interrupt", action="store_true", help="probe rollback and session reset")
    args = parser.parse_args()
    if args.interrupt:
        if args.studio:
            parser.error("--interrupt uses the live profile")
        args.seconds = 10
        args.source_images = True
    if args.seconds <= 0:
        parser.error("--seconds must be positive")
    os.environ["QWENDIVE_NATIVE"] = "1"
    start = time.monotonic()
    with args.output.open("x") as output, connect() as link:
        print(link.info["model"], round(time.monotonic()-start, 2), "s to load", flush=True)
        replay(link, args.directory, args.seconds, "studio" if args.studio else "live", output, not args.source_images, args.interrupt)


if __name__ == "__main__":
    main()
