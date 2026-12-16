#!/usr/bin/env python3
"""Check the seven Taccuino scenes against fresh virtual pointer results."""

import argparse
import asyncio
import os
import re
import sys
from bisect import bisect_right


def window_id(line: bytes) -> str:
    if not re.fullmatch(rb"[1-9][0-9]{0,9}\n", line) or int(line) > 0xFFFFFFFF:
        raise ValueError("Expected a positive window ID on the target's first line")
    return line[:-1].decode()


async def capture(interval_ms, max_edge, *, stream=False, delta=False, anchor=False,
                  adaptive=False, challenge=False, micro=False):
    children = []
    env = dict(os.environ, QWENDIVE_TIMING="1")
    # System Python can inject a different SDK from the one selected by Swift.
    env.pop("SDKROOT", None)

    async def launch(script, *args):
        process = await asyncio.create_subprocess_exec(
            "swift", f"mac/{script}.swift", *args,
            stdout=asyncio.subprocess.PIPE, env=env,
        )
        children.append(process)
        return process

    try:
        scene_flags = ["--challenge"] if challenge else ["--micro"] if micro else []
        target = await launch("target", *scene_flags)
        wid = window_id(await asyncio.wait_for(target.stdout.readline(), 30))
        options = (("--stream", stream), ("--delta", delta), ("--anchor", anchor), ("--adaptive", adaptive))
        flags = [flag for flag, enabled in options if enabled]
        client = await launch(
            "qwendive", "--window", wid, "--seconds", "14",
            "--interval-ms", str(interval_ms), "--max-edge", str(max_edge), *flags,
        )
        outputs = await asyncio.wait_for(
            asyncio.gather(target.communicate(), client.communicate()), 25
        )
        return [out.decode() for out, _ in outputs], [p.returncode for p in children]
    finally:
        for process in children:
            if process.returncode is None:
                try:
                    process.kill()
                except ProcessLookupError:
                    pass
                await process.wait()


def timed_lines(output):
    for line in output.splitlines():
        if line.startswith("uptime="):
            stamp, value = line.split(" ", 1)
            yield float(stamp[len("uptime="):]), value


def matches(scene, reply):
    if scene == "absent":
        return reply == "W"
    if not reply.startswith("C "):
        return False
    left, top, right, bottom = map(int, re.findall(r"\d+", scene))
    x, y = map(int, reply.split()[1:])
    return left <= x <= right and top <= y <= bottom


def check(target, client):
    events = list(timed_lines(target))
    times = [stamp for stamp, _ in events]
    replies = [[] for _ in events]
    for stamp, value in timed_lines(client):
        index = bisect_right(times, stamp) - 1
        if index < 0:
            raise ValueError("Result before initial draw")
        replies[index].append((value, (stamp - times[index]) * 1000))

    passed = 0
    for i, second in enumerate((0, 3, 5, 7, 9, 11, 13)):
        label = "startup" if i == 0 else f"{second:2}s"
        if i >= len(events):
            print(f"MISS {label} missing draw")
            continue
        scene, _, event = events[i][1].partition(" event=")
        if event:
            label += f" event={event}"
        results = replies[i]
        ok = bool(results) and all(matches(scene, value.partition(" (")[0]) for value, _ in results)
        passed += int(ok)
        detail = ", ".join(f"{value} event-to-result {ms:.0f} ms" for value, ms in results)
        print("PASS" if ok else "MISS", label, scene, "->", detail or "no reply")
    print(f"{passed}/7 passed, {7 - passed} missed")
    return passed == 7


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interval-ms", type=int, default=200, metavar="N",
                        help="Delay between captures in ms (20–2000, default 200)")
    parser.add_argument("--max-edge", type=int, default=720, metavar="N",
                        help="Longest full inference image edge in pixels (default 720)")
    parser.add_argument("--stream", action="store_true", help="Use continuous window capture instead of polling")
    parser.add_argument("--delta", action="store_true", help="Enable client delta processing")
    parser.add_argument("--anchor", action="store_true", help="Reuse the last full frame (experimental, requires --delta)")
    parser.add_argument("--adaptive", action="store_true", help="Use native-detail crops (requires --delta)")
    scene = parser.add_mutually_exclusive_group()
    scene.add_argument("--challenge", action="store_true", help="Test lookalike labels and target movement")
    scene.add_argument("--micro", action="store_true", help="Test a small button in three table rows")
    args = parser.parse_args()
    if args.anchor and not args.delta:
        parser.error("--anchor requires --delta")
    if args.adaptive and not args.delta:
        parser.error("--adaptive requires --delta")
    if not 20 <= args.interval_ms <= 2000:
        parser.error("--interval-ms must be between 20 and 2000")
    if args.max_edge <= 0:
        parser.error("--max-edge must be positive")
    try:
        (target, client), codes = asyncio.run(capture(
            args.interval_ms, args.max_edge, stream=args.stream, delta=args.delta,
            anchor=args.anchor, adaptive=args.adaptive, challenge=args.challenge, micro=args.micro,
        ))
        passed = check(target, client)
        if any(codes):
            print(f"Exit codes: target={codes[0]}, client={codes[1]}", file=sys.stderr)
            print(client, file=sys.stderr)
        return int(not passed or any(codes))
    except asyncio.TimeoutError:
        sys.exit("Timed out waiting for the target or client")
    except (OSError, ValueError) as error:
        sys.exit(str(error))


if __name__ == "__main__":
    sys.exit(main())
