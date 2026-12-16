"""Generate identical synthetic media on the Mac and score Spark precision runs."""
import argparse
import base64
import hashlib
import json
import tempfile
from pathlib import Path

from lab.realtime_check import frame, in_order, utterance
from realtime.link import connect
from realtime.report import timing

A = ["Lily Adams", "James Cole", "Nora Scott"]
B = ["Emma Stone", "Paul Brown", "David Day"]
C = ["Alex Lake", "John West", "Amy Bell"]
D = ["Grace King", "Simon Page", "Julia Park"]

# Each group starts a fresh session. Answers never enter the prompt.
CASES = [
    ("default", [
        ("quiet", A, "", [], 4),
        ("first", A, "Who is the first customer? Just the name.", [A[0]], 3),
        ("followup", A, "And who is the last one?", [A[2]], 3),
        ("update", B, "Who is in the middle of this new list?", [B[1]], 3),
        ("correction", B, "Read the first, actually no, read only the last customer.", [B[2]], 4),
        ("list", C, "Read the three names in order, from top to bottom.", C, 6),
    ]),
    ("default", [
        ("one", D, "What name is in the second row?", [D[1]], 3),
        ("recall", [], "The table is hidden now. Repeat the name you just read.", [D[1]], 3),
        ("replace", C, "What is the first name and surname in this list?", [C[0]], 3),
    ]),
    ("notes", [
        ("pin", A, "Please pin a note with the name of the first customer.", [A[0]], 4),
        ("erase", A, "Please erase the last note.", [], 4),
    ]),
]


def fixture(path):
    with tempfile.TemporaryDirectory() as tmp, path.open("x") as out:
        tick = 0
        for session, (profile, turns) in enumerate(CASES):
            for name, names, question, _, tail in turns:
                pcm = utterance(question, Path(tmp)/(name+".wav"), tail) if question else bytes(tail*32000)
                for off in range(0, len(pcm), 32000):
                    tick += 1
                    audio, image = pcm[off:off+32000], frame(names, tick)
                    row = dict(session=session, profile=profile, turn=name,
                               audio=base64.b64encode(audio).decode(), image=base64.b64encode(image).decode(),
                               digest=hashlib.sha256(audio+image).hexdigest())
                    out.write(json.dumps(row)+"\n")


def correct(name, words, targets):
    if name == "quiet":
        return not words
    if name == "pin":
        return words == "NOTE|" + targets[0]
    if name == "erase":
        return words == "ERASE"
    distractors = set(A+B+C+D) - set(targets)
    return in_order(targets, words) and not any(n.lower() in words.lower() for n in distractors)


def score(media, rows):
    if not rows or len(media) != len(rows):
        raise ValueError("Incomplete replay")
    if len({r["mode"] for r in rows}) != 1:
        raise ValueError("Multiple modes in one replay")
    by_turn = {}
    for packet, row in zip(media, rows):
        if any(packet[key] != row[key] for key in ("session","turn","digest","profile")):
            raise ValueError("Input mismatch")
        if "audio" in packet and hashlib.sha256(
                base64.b64decode(packet["audio"])+base64.b64decode(packet["image"])).hexdigest() != packet["digest"]:
            raise ValueError("Invalid media digest")
        by_turn.setdefault(row["turn"], []).append(row)
    turns = {}
    for _, cases in CASES:
        for name, _, _, targets, _ in cases:
            turn = by_turn[name]
            words = "".join(r["text"] for r in turn).strip()
            ends = sum(r["end"] for r in turn)
            matched = correct(name, words, targets) and ends == int(name != "quiet")
            if name in ("pin", "erase") and matched:
                end = next(i for i,r in enumerate(turn) if r["end"])
                matched = not any(r["text"].strip() for r in turn[end+1:])
            turns[name] = dict(text=words, match=matched, ends=ends,
                               first=next((i for i,r in enumerate(turn,1) if r["text"].strip()),None))
    return dict(blocks=len(rows), projections=rows[0]["projections"],
                matches=sum(t["match"] for t in turns.values()),
                over_budget=sum(r["ms"]>1000 for r in rows),
                ms=timing([r["ms"] for r in rows]),
                text_ms=timing([r["ms"] for r in rows if r["text"].strip()]),
                total_ms=round(sum(r["ms"] for r in rows),2), turns=turns)


def interruption(link, profile, initial, correction, out):
    """Switch lists and start a spoken correction on the first partial answer."""
    link.start(profile, adaptive=False)
    size = link.block_ms * 32
    n = 0
    words = ""
    for piece, names in ((initial, A), (correction, B)):
        for off in range(0, len(piece), size):
            n += 1
            r = link.push(piece[off:off+size], frame(names, n))
            print(json.dumps(dict(profile=profile, block=n, segment=names[0], block_ms=link.block_ms,
                                  interrupted=r.get("interrupted", False),
                                  text=r["text"], listen=r["listen"], end=r["end"])),
                  file=out, flush=True)
            if names == A and r["text"].strip():
                if r["end"]:
                    return False
                break
            if names == B:
                words += r["text"]
        else:
            if names == A:
                return False
    return correct("correction", words, [B[-1]])


def check_interruptions(path, profiles, immediate):
    with tempfile.TemporaryDirectory() as tmp:
        initial = utterance("Read all three customer names in order.", Path(tmp)/"init.wav", 2)
        correction = utterance("Stop. Now only the last name on the new list.", Path(tmp)/"stop.wav", 6)
    if immediate:
        # Move the half-second lead-in to the tail without dropping any speech.
        correction = correction[16000:] + bytes(16000)
    with path.open("x") as out, connect() as link:
        passed = True
        for profile in profiles:
            ok = interruption(link, profile, initial, correction, out)
            print(profile, "PASS" if ok else "FAIL")
            passed &= ok
        return int(not passed)


def read(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--interrupt", action="store_true", help="Replay a correction on the Spark")
    parser.add_argument("--immediate", action="store_true", help="Start correction without the initial 500 ms silence")
    parser.add_argument("--profile", action="append", help="Interruption profile, repeat to compare")
    parser.add_argument("media", type=Path, help="Media file or new interruption trace")
    parser.add_argument("results", type=Path, nargs="*")
    args = parser.parse_args()
    if args.interrupt:
        if args.results:
            parser.error("--interrupt takes one output path")
        raise SystemExit(check_interruptions(args.media, args.profile or ("default", "fp8"), args.immediate))
    if args.profile or args.immediate:
        parser.error("--profile and --immediate require --interrupt")
    if args.results:
        packets = read(args.media)
        for path in args.results:
            print(path.name, json.dumps(score(packets,read(path))))
    else:
        fixture(args.media)
