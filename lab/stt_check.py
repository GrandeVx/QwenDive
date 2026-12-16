"""Pair local recognizers on identical synthetic Italian utterances, without opening a mic."""
import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

from lab.conversation_check import audio_set
from lab.live_voice import BLOCK, MODEL, RATE
from lab.omni_check import word_errors
from lab.parakeet import check_model, transcribe


def vosk_text(model, pcm):
    from vosk import KaldiRecognizer
    recognizer = KaldiRecognizer(model, RATE)
    segments = []
    for i in range(0, len(pcm), BLOCK*2):
        if recognizer.AcceptWaveform(pcm[i:i+BLOCK*2]):
            segments.append(json.loads(recognizer.Result())["text"])
    segments.append(json.loads(recognizer.FinalResult())["text"])
    return " ".join(s for s in segments if s)


def compare(sounds, recognize):
    rows = []
    recognize(next(iter(sounds.values())))  # Exclude first load from per-clip timings.
    for expected, pcm in sounds.items():
        start = time.monotonic()
        text = recognize(pcm)
        ms = round(1000 * (time.monotonic()-start))
        edits, count = word_errors(expected, text)
        rows.append(dict(expected=expected, text=text, ms=ms, errors=edits, words=count))
    errors = sum(r["errors"] for r in rows)
    words = sum(r["words"] for r in rows)
    return dict(correct=sum(r["errors"] == 0 for r in rows), clips=len(rows), errors=errors,
                words=words, wer=errors/words, median_ms=statistics.median(r["ms"] for r in rows), rows=rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clips-from", type=Path, help="Reuse the seven clips from an omni_check suite")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new report filename")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    from vosk import Model, SetLogLevel
    SetLogLevel(-1)
    check_model()
    model = Model(str(MODEL))
    with tempfile.TemporaryDirectory() as folder:
        sounds = audio_set(Path(folder), args.clips_from)
    report = {}
    for name, recognize in [("vosk", lambda pcm: vosk_text(model, pcm)), ("parakeet", transcribe)]:
        report[name] = compare(sounds, recognize)
        print(name, {k: v for k, v in report[name].items() if k != "rows"}, flush=True)
    with args.output.open("x") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
