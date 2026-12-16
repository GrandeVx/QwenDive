"""Replay paired Italian corrections without real audio input or a real account."""
import argparse
import json
import wave
from pathlib import Path
from statistics import median

from lab import continuous
from lab.omni_check import BYTES_MS, SCENES, clips


def score(events, state):
    predictions = [e for e in events if e["kind"] == "prediction"]
    preparations = [e for e in events if e["kind"] == "prefill"]
    stops = [e["result"] for e in events if e["kind"] == "stop"]
    finals = [e["ms"] for e in events if e["kind"] == "final"]
    clicks = [e for e in events if e["kind"] == "click"]
    reused = [e for e in predictions if e["cached"] is not None and e["cached"] > 0]
    clean = not any(state[k] for k in ("open_editor", "open_menu", "query", "changes"))
    ok = clean and state["matches"] == 4 and state["filters"] == dict(status="Pagata", customer="", month="2026-03")
    goals = [dict(goal=e.get("goal"), ms=e["resolve_ms"]) for e in predictions if "resolve_ms" in e]
    return dict(passed=bool(ok and stops and stops[-1] == "F"), state_ok=ok, stops=stops, observed=state,
                goals=goals,
                finals_ms=finals, clicks_ms=[e["ms"] for e in clicks],
                partial_clicks=sum(e["phase"] == "partial" for e in clicks),
                exact_reuse=sum(e["kind"] == "reuse" for e in events),
                cancelled=sum(e["kind"] == "cancelled" for e in events),
                stale=sum(e["kind"] == "stale" for e in events),
                predicted=len(predictions), cache_hits=len(reused),
                prefill_ms=[e.get("backend_ms") for e in preparations],
                prefill_errors=sum("error" in e for e in preparations),
                checkpoints_ms=[e["backend_ms"] for e in events if e["kind"] == "checkpoint" and e.get("prefill")],
                checkpoints_cancelled=sum(e["kind"] == "checkpoint" and "cancelled" in e for e in events),
                partial_ms=[e["backend_ms"] for e in predictions if e.get("phase") == "partial"],
                cached_tokens=[e["cached"] for e in predictions],
                median_backend_ms=median(e["backend_ms"] for e in predictions) if predictions else None)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--clips-from", type=Path)
    parser.add_argument("--images", nargs="+", type=int, choices=range(1,9), default=[1,3,6])
    parser.add_argument("--early", action="store_true")
    parser.add_argument("--prefill", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--isolated", action="store_true")
    native = parser.add_mutually_exclusive_group()
    native.add_argument("--native", action="store_true")
    native.add_argument("--native-text", action="store_true")
    parser.add_argument("--incremental", action="store_true")
    parser.add_argument("--focus", action="store_true")
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    sounds = clips(args.output, ["correction"], args.clips_from)
    first, correction = (sounds[t] for _, t in SCENES["correction"][0])
    rows = []
    for index, gap in enumerate((200, 2400, 6500)):
        path = args.output / f"correction-{gap}.wav"
        with wave.open(str(path), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            file.writeframes(bytes(400*BYTES_MS) + first + bytes(gap*BYTES_MS)
                             + correction + bytes(1700*BYTES_MS))
        # Rotate the order so one configuration does not always run first.
        for images in args.images[index:] + args.images[:index]:
            trial = argparse.Namespace(wav=path, seed=73, mic=False, images=images, preview_ms=480,
                                       prefill=args.prefill and not args.native, native=args.native, isolated=args.isolated,
                                       early=args.early, incremental=args.incremental, native_text=args.native_text, focus=args.focus,
                                       output=args.output/f"{gap}-{images}")
            row = dict(gap_ms=gap, images=images, early=args.early, prefill=trial.prefill, native=args.native,
                       isolated=args.isolated or args.native or args.native_text, native_text=args.native_text,
                       incremental=args.incremental, focus=args.focus, **score(*continuous.run(trial)))
            rows.append(row)
            print("RESULT", gap, images, row["passed"], row["stops"], row["cache_hits"], flush=True)
            (args.output/"report.json").write_text(json.dumps(rows, indent=2)+"\n")
    return 0 if all(r["passed"] for r in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
