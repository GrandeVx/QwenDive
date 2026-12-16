"""Replay static fictional screens and PCM with controlled transport timing."""
import argparse
import json
import os
import time
from pathlib import Path

from native.diagnostics.revision import percentiles
from realtime.link import connect


def schedule(packets, spans, mode):
    # Hold the packets immediately after each fixture's 500 ms leading silence.
    # No extra silence in the PCM. Catch up to the original clock after each burst.
    starts = {(span["start"]+1)*25 for span in spans}
    release = 0
    for i in range(packets):
        if mode == "delayed" and i in starts:
            release = i*20+260
        yield max(release, (i+1)*20)


def replay(link, directory, name, mode, sync, dialogue_ms=0):
    period = 10 if dialogue_ms == 1000 else 5
    media = directory/"media"
    spans = json.loads((media/f"{name}.json").read_text())
    pcm = (media/f"{name}.pcm").read_bytes()
    if len(pcm) != spans[-1]["stop"]*16000:
        raise ValueError("Incomplete audio")
    # Final 100 ms hop lets the worker settle the last real decision.
    pcm += bytes(-len(pcm) % (period*3200) + 3200)
    link.start("actions")
    link.video((media/f"{name}.png").read_bytes())
    rows = []
    start = time.monotonic()

    def drain():
        r = link.result()
        r["arrival_ms"] = round((time.monotonic()-start)*1000, 3)
        rows.append(r)

    for i, target in enumerate(schedule(len(pcm)//640, spans, mode)):
        if mode == "ahead":
            # Submit a complete unit plus one hop before reading its decision.
            if i>=period*5+5 and (i-5)%(period*5)==0:
                while link.pending:
                    drain()
        else:
            while link.pending and link.available():
                drain()
            time.sleep(max(0, start+target/1000-time.monotonic()))
        link.sample(pcm[i*640:(i+1)*640])
    while link.pending:
        drain()
    if len(rows)*3200 != len(pcm):
        raise ValueError("Missing replies")
    label = {500: "dialogue", 1000: "dialogue-1s"}.get(dialogue_ms, "sync" if sync else "revision")
    (directory/f"{name}-{label}-{mode}.json").write_text(json.dumps(rows))
    return summarize(rows, sync, period)


def summarize(rows, sync, period=5):
    closed = []
    for i, r in enumerate(rows, 1):
        if (r["seq"] != i or r["audio_tokens"] != 1 or r["audio_window_blocks"] != (i-1)%period+1
                or r["unit_closed"] != (i%period==0) or r.get("sync_media", False) != sync):
            raise ValueError(f"Bad media sequence at {i}")
        if not r["unit_closed"]:
            continue
        if sync:
            if r["revoked"]:
                if (r["text"] or r["end"] or not r["listen"] or r["output_tokens"]
                        or r["discard"] not in ("voice", "frame", "timeout")):
                    raise ValueError("Speculative output escaped rollback")
            elif r["ahead_ms"]<100 or r["discard"]:
                raise ValueError("Premature commit")
            # Unit + image groups (start, 64 tokens, end) + speech + close.
            images = len(r.get("observed_frames", [0]))
            if period == 10 and images != 1:
                raise ValueError("Expected one visual observation")
            expected = 2+66*images+period+(1 if r["revoked"] else r["output_tokens"])
            expected -= r.get("evicted_tokens", 0)
            if r["context_tokens"]-rows[i-2]["context_tokens"] != expected:
                raise ValueError("Speculative IDs left in the KV cache")
        closed.append(r)
    return dict(decisions=len(closed),
                revoked=[r["seq"]//period for r in closed if r["revoked"]],
                forced=[r["seq"]//period for r in closed if r["forced_listen"]],
                timeouts=sum(r.get("discard")=="timeout" for r in closed),
                close_ms=percentiles(r["arrival_ms"]-100*r["seq"] for r in closed) if "arrival_ms" in rows[0] else None,
                wait_ms=percentiles(r.get("sync_wait_ms", 0) for r in closed),
                output={r["seq"]//period:r["text"] for r in closed if r["text"]})


def check_interruptions(link, directory):
    """Challenge the same spontaneous POINT with three kinds of interruption."""
    media = directory/"media"
    for case in ("control", "voice", "frame", "timeout"):
        link.start("actions")
        link.video((media/"search.png").read_bytes())
        for _ in range(5):
            link.submit(bytes(3200))
        rows = [link.result() for _ in range(4)]
        if case in ("voice", "frame"):
            time.sleep(.2)
        if case == "frame":
            link.video((media/"channel.png").read_bytes())
        if case != "timeout":
            # 100 ms above the worker's acoustic threshold.
            link.submit(b"\x00\x04"*1600 if case == "voice" else bytes(3200))
        while link.pending:
            rows.append(link.result())
        r = rows[4]
        if case=="control":
            if r["revoked"] or not r["text"].startswith("POINT|"):
                raise ValueError("No control proposal to challenge")
        elif r["discard"] != case or not r["revoked"]:
            raise ValueError(f"{case} failed to revoke decision")
        if link.frame == 2 and rows[-1]["frame"] != 2:
            raise ValueError("Updated frame was dropped")
        (directory/f"check-{case}.json").write_text(json.dumps(rows))
        summarize(rows, True)
        print(case, r["discard"], r["discarded_tokens"], r["text"], flush=True)


def report(directory):
    def read(name):
        return json.loads((directory/f"{name}.json").read_text())

    result = {}
    for profile in ("revision", "sync"):
        result[profile] = {}
        for mode in ("paced", "delayed", "ahead"):
            closed, outputs = [], {}
            for name in ("search", "channel"):
                rows = read(f"{name}-{profile}-{mode}")
                spans = json.loads((directory/"media"/f"{name}.json").read_text())
                if len(rows) != spans[-1]["stop"]*5+1:
                    raise ValueError(f"Incomplete replay for {name}")
                outputs[name] = summarize(rows, profile=="sync")["output"]
                closed.extend(r for r in rows if r["unit_closed"])
            if mode=="paced":
                baseline = closed

            def changed(*keys):
                return sum(any(r[k]!=b[k] for k in keys) for r, b in zip(closed, baseline))

            result[profile][mode] = dict(
                decisions=len(closed), forced=sum(r["forced_listen"] for r in closed),
                revoked=sum(r["revoked"] for r in closed),
                timeouts=sum(r.get("discard")=="timeout" for r in closed),
                changed_text=changed("text"), changed_result=changed("text","end","listen","context_tokens"),
                different_revocation=changed("revoked","forced_listen"),
                close_ms=percentiles(r["arrival_ms"]-100*r["seq"] for r in closed) if mode!="ahead" else None,
                wait_ms=percentiles(r["sync_wait_ms"] for r in closed) if profile=="sync" else None,
                output=outputs)
    result["checks"] = {}
    for case in ("control","voice","frame","timeout"):
        rows = read(f"check-{case}")
        summarize(rows, True)
        result["checks"][case] = {k:rows[4][k] for k in
                                 ("text","revoked","discard","discarded_tokens","context_tokens","sync_wait_ms")}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--sync", action="store_true")
    parser.add_argument("--dialogue", action="store_true", help="Replay the read-only conversation profile")
    parser.add_argument("--second", action="store_true", help="Use one-second decisions with --dialogue")
    parser.add_argument("--checks", action="store_true")
    parser.add_argument("--report", action="store_true", help="Summarize existing replays offline")
    parser.add_argument("--modes", nargs="+", choices=("paced", "delayed", "ahead"), default=["paced","delayed","ahead"])
    args = parser.parse_args()
    if args.second and not args.dialogue:
        parser.error("--second requires --dialogue")
    if args.dialogue and (args.report or args.checks or args.sync):
        parser.error("--dialogue runs a separate replay, use it alone with --modes")
    if args.report:
        print(json.dumps(report(args.directory), indent=2))
        raise SystemExit(0)
    if args.checks and not args.sync:
        parser.error("--checks requires --sync")
    sync = args.sync or args.dialogue
    os.environ.update(QWENDIVE_NATIVE="1", QWENDIVE_REVISE="1", QWENDIVE_SYNC=str(int(sync)))
    dialogue_ms = 1000 if args.second else 500 if args.dialogue else 0
    with connect(dialogue_ms=dialogue_ms) as engine:
        if args.checks:
            check_interruptions(engine, args.directory)
        for mode in ([] if args.checks else args.modes):
            for scene in ("search", "channel"):
                result = replay(engine, args.directory, scene, mode, sync, dialogue_ms)
                if mode=="ahead":
                    del result["close_ms"]
                print(scene, mode, result, flush=True)
