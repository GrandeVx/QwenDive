"""Replay the same correction with two local recognizers against the isolated ledger."""
import argparse
import json
import wave
from pathlib import Path

from lab import live_voice
from lab.omni_check import BYTES_MS, SCENES, clips


def score(path):
    state = json.loads((path/"observed.json").read_text())
    events = json.loads((path/"events.json").read_text())
    stops = [e for e in events if e["kind"] == "stop"]
    clean = not state["changes"] and not state["open_menu"] and not state["open_editor"]
    ok = clean and state["filters"] == dict(status="Pagata", month="2026-03", customer="")
    times = {key: [e["ms"] for e in events if e["kind"] == key]
             for key in ("activity", "partial", "final", "stop")}
    decisions = []
    for stop in stops:
        trace = path / f"turn-{stop['revision']}" / "trace.jsonl"
        if trace.exists():
            decisions.extend(json.loads(line) for line in trace.read_text().splitlines())
    return dict(observed=state, times=times, stops=[e["result"] for e in stops],
                decisions=[{k: row[k] for k in ("action", "original_action", "verifier", "criteria_checks", "interrupted")
                            if k in row} for row in decisions],
                transcripts=[e["text"] for e in events if e["kind"] == "final"],
                goals=[e["text"] for e in events if e["kind"] == "goal"],
                passed=bool(ok and state["matches"] == 4 and stops and stops[-1]["result"] == "F"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips-from", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    data = clips(args.output, ["correction"], args.clips_from)
    first, correction = (text for _, text in SCENES["correction"][0])
    rows = []
    for gap in (200, 2400, 6500):
        path = args.output / f"correction-{gap}.wav"
        with wave.open(str(path), "wb") as file:
            file.setparams((1, 2, 16000, 0, "NONE", "NONE"))
            file.writeframes(bytes(400*BYTES_MS) + data[first] + bytes(gap*BYTES_MS)
                             + data[correction] + bytes(1700*BYTES_MS))
        for stt in ("vosk", "parakeet"):
            folder = args.output / f"{gap}-{stt}"
            live_voice.main(["--stt", stt, "--conversation", "--wav", str(path), "--output", str(folder)])
            row = dict(gap_ms=gap, stt=stt, **score(folder))
            rows.append(row)
            print(stt, gap, row["passed"], row["goals"], flush=True)
            (args.output/"report.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2)+"\n")
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
