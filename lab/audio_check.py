"""Summarize an isolated encoder probe and check against the paired media."""
import base64
import hashlib
import json
import sys
from pathlib import Path
from statistics import mean

from lab.precision_check import CASES, correct
from realtime.duplex import Activity
from realtime.report import timing


def profile(rows, period):
    if [r["at"] for r in rows] != list(range(period, 36001, period)) or any(
            r["tokens"] != r["at"]//100 - (r["at"]-period)//100 for r in rows):
        raise ValueError("Missing or misaligned audio features")
    queue = []
    ready = []
    complete = []
    finish = 0
    for row in rows:
        at = row["at"]
        wait = max(0, finish-at)
        queue.append(round(wait, 3))
        finish = at + wait + row["ms"]
        # A 200 ms encoder straddles alternate 500 ms decision boundaries.
        if 500 % period == 0 and row["tokens"]:
            if (at-max(period, 100)) % 500 == 0:
                ready.append(round(finish-at+max(period, 100), 3))
            if at % 500 == 0:
                complete.append(round(finish-at+500, 3))
    return dict(blocks=len(rows), service_ms=timing([r["ms"] for r in rows]),
                compute_ms_per_second=round(sum(r["ms"] for r in rows)/36, 1),
                over_budget=sum(r["ms"] > period for r in rows),
                mel_first_4s_ms=timing([r["mel"] for r in rows if r["at"] <= 4000]),
                mel_20_30s_ms=timing([r["mel"] for r in rows if 20000 < r["at"] < 30000]),
                projected_queue_ms=timing(queue), projected_first_ms=timing(ready),
                projected_all_five_ms=timing(complete))


def evaluate(media, rows):
    expected = [(m["digest"], m["turn"], off) for m in media for off in (0, 16000)]
    if [(r["digest"], r["turn"], r["offset"]) for r in rows] != expected:
        raise ValueError("Decision stream and media differ")
    turns = {}
    for mode, cases in CASES:
        if mode != "default":
            continue
        for name, _, _, targets, _ in cases:
            group = [r for r in rows if r["turn"] == name]
            if not group:
                raise ValueError(f"Missing turn {name}")
            text = "".join(r["text"] for r in group).strip()
            ends = sum(r["end"] for r in group)
            turns[name] = dict(text=text, ends=ends, match=correct(name, text, targets)
                               and ends == int(name != "quiet"))
    return dict(matches=sum(t["match"] for t in turns.values()), turns=turns)


def pause_boundaries(media, period):
    """Project which pauses would be visible at a fixed decision cadence."""
    session = None
    releases = {}
    exposed = []
    for row in media:
        if row["session"] != session:
            activity = Activity()
            session = row["session"]
            at = 0
        raw = base64.b64decode(row["audio"])
        for i in range(0, len(raw), 640):
            at += 20
            active = activity.active
            activity.feed(raw[i:i+640])
            turn = row["turn"]
            if active and not activity.active:
                releases[turn] = at
            if not active and activity.active and turn in releases:
                previous = releases.pop(turn)
                if previous + (-previous) % period < at:
                    exposed.append(turn)
    return dict(last_release_wait_ms={name: (-at) % period for name, at in releases.items()},
                exposed_internal_pauses=exposed)


def summarize(media, trace):
    media = [m for m in media if m["profile"] == "default"]
    for row in media:
        data = base64.b64decode(row["audio"]) + base64.b64decode(row["image"])
        if hashlib.sha256(data).hexdigest() != row["digest"]:
            raise ValueError("Corrupt media")
    if not trace or trace[-1]["kind"] != "done":
        raise ValueError("Incomplete trace")
    result = dict(seconds=len(media), minimum=[r for r in trace if r["kind"] == "minimum"])
    result["hypothetical_decision_periods"] = {str(p): pause_boundaries(media, p) for p in (500, 100)}
    for period in (500, 200, 100, 20):
        subset = [r for r in trace if r["period"] == period]
        stats = profile([r for r in subset if r["kind"] == "encoder"], period)
        if period != 500:
            cos, = [r["cosine"] for r in subset if r["kind"] == "similarity"]
            if len(cos) != 360:
                raise ValueError("Incomplete embedding comparison")
            stats["mean_cosine_vs_500"] = round(mean(cos), 5)
        if period != 200:
            stats["replay"] = evaluate(media, [r for r in subset if r["kind"] == "decision"])
        result[str(period)] = stats
    return result


if __name__ == "__main__":
    with Path(sys.argv[1]).open() as source, Path(sys.argv[2]).open() as log:
        trace = [json.loads(line[6:]) for line in log if line.startswith("TRACE ")]
        print(json.dumps(summarize(map(json.loads, source), trace), indent=2))
