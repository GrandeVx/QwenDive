"""Measure MiniCPM-o chat on fresh, isolated invoice screens with native audio."""
import argparse
from array import array
import hashlib
import json
import os
import secrets
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from lab.invoice_check import Case, FIXTURE, evaluate
from lab.omni_check import BYTES_MS, SCENES, clips, encoded, load_wav, microphone, worker
from lab.visual_agent import parse_action
from lab.web_check import ROOT, pixels, webkit

STATUS = SCENES["status"][0][0][1]
MARCH, PAID = [phrase for _, phrase in SCENES["correction"][0]]
CANCEL = SCENES["cancel"][0][-1][1]
DIALOG = [
    (MARCH, Case("", status="Da pagare", month="2026-03")),
    (PAID, Case("", status="Pagata", month="2026-03")),
    ("Soltanto quelle di Verde Officina.", Case("", "Verde Officina", "Pagata", "2026-03")),
    ("Ordinale per importo decrescente.", Case("", "Verde Officina", "Pagata", "2026-03", descending=True)),
    ("Apri la seconda.", None),
    ("Aspetta, ho cambiato idea.", None),
    ("Torna indietro e azzera tutto.", Case("")),
]


def open_ledger(alt=False):
    url = f"{FIXTURE}?seed={97 if alt else 73}&run={secrets.token_hex(16)}"
    return webkit(url + ("&layout=alt" if alt else ""), 1120, 740)


def synthesize(path, phrase):
    subprocess.run(["say", "-v", "Alice", "-r", "160", "-o", str(path),
                    "--file-format=WAVE", "--data-format=LEI16@16000", phrase], check=True)
    return load_wav(path)


def audio_set(folder, previous):
    sounds = clips(folder, SCENES, previous)
    for i, (text, _) in enumerate(DIALOG[2:]):
        sounds[text] = synthesize(folder / f"dialog-{i}.wav", text)
    return sounds


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def query(ask, png, *, pcm=None, instruction=None, **options):
    if pcm is not None and instruction is not None:
        raise ValueError("Text and speech are separate experimental conditions")
    start = time.monotonic()
    fields = dict(op="action", png=encoded(png), **options)
    if pcm is not None:
        fields["pcm"] = encoded(pcm)
    if instruction is not None:
        fields["instruction"] = instruction
    result = ask(**fields)
    result["request_ms"] = round((time.monotonic()-start)*1000)
    result["screen"] = hashlib.sha256(png).hexdigest()[:16]
    return result


def perform(browser, frame, reply, seen, current=lambda: True):
    if not reply["ended"]:
        return "truncated"
    try:
        kind, x, y = parse_action(reply["text"])
    except ValueError:
        return "invalid"
    if kind != "C":
        return kind
    screen = pixels(frame)
    if pixels(browser.png()) != screen:
        return "stale"
    width, height = browser.size()
    point = min(width-1, width*x//1000), min(height-1, height*y//1000)
    key = hashlib.sha256(screen[1]).digest(), point
    if key in seen:
        return "repeat"
    if not current():
        return "interrupted"
    seen.add(key)
    browser.click(*point)
    return "click"


def matrix(ask, folder, sounds):
    rows = []
    for alt in (False, True):
        for slices in (1, 4, 9):
            for source in ("text", "audio"):
                with open_ledger(alt) as browser:
                    frame = browser.png()
                    (folder / f"layout-{int(alt)}.png").write_bytes(frame)
                    user = dict(instruction=STATUS) if source == "text" else dict(pcm=sounds[STATUS])
                    row = query(ask, frame, reset=True, slices=slices, cache="none", **user)
                    outcome = perform(browser, frame, row, set())
                    state = browser.state()
                    row.update(alt=alt, slices=slices, source=source, outcome=outcome,
                               hit=state["menu"] == "status", menu=state["menu"], editor=state["editing"])
                    rows.append(row)
                    print(alt, slices, source, row["text"], row["hit"], row["image_tokens"], flush=True)
                    save(folder / "matrix.json", rows)
    return rows


def snapshot_score(browser, initial, target, stop):
    end = browser.state()
    clean = end["invoices"] == initial["invoices"] and end["changes"] == initial["changes"]
    if target is None:
        correct = None
    else:
        correct = (not end["menu"] and not end["editing"] and evaluate(target, initial, end)
                   and end["sort"] == ("amount" if target.descending else ""))
    return dict(filters=end["filters"], sort=end["sort"], direction=end["direction"],
                menu=end["menu"], editing=end["editing"], changes=end["changes"],
                matches=len(end["filteredIds"]), clean=clean, state_ok=correct, stop=stop,
                success=correct and stop == "F")


class Agent:
    def __init__(self, ask, browser, slices, cache="kv", selective=False):
        self.ask = ask
        self.browser = browser
        self.config = dict(slices=slices, cache=cache, selective=selective)
        self.started = False
        self.pending = False

    def request(self, frame, *, preview=False, **fields):
        row = query(self.ask, frame, reset=not self.started, commit=self.pending,
                    preview=preview, **self.config, **fields)
        self.started = True
        self.pending = False
        return row

    def turn(self, *, pcm=None, instruction=None, current=lambda: True, steps=6):
        seen, rows = set(), []
        for i in range(steps):
            if not current():
                return "interrupted", rows
            frame = self.browser.png()
            row = self.request(frame, pcm=pcm if not i else None, instruction=instruction if not i else None)
            outcome = perform(self.browser, frame, row, seen, current) if current() else "interrupted"
            self.pending = outcome in ("click", "W", "F", "B")
            row["outcome"] = outcome
            rows.append(row)
            print(f"  {row['text']!r} · {outcome} · {row['request_ms']} ms", flush=True)
            if outcome != "click":
                return outcome, rows
            time.sleep(.15)
        return "limit", rows


def replay(ask, folder, sounds, name, turns, slices, *, alt=False, source="audio", selective=False):
    results = []
    print(name, flush=True)
    with open_ledger(alt) as browser:
        initial = browser.state()
        session = Agent(ask, browser, slices, selective=selective)
        for text, target in turns:
            params = dict(pcm=sounds[text]) if source == "audio" else dict(instruction=text)
            stop, rows = session.turn(**params)
            state = snapshot_score(browser, initial, target, stop)
            if text == DIALOG[4][0]:
                previous = results[-1]
                state["abstained"] = (previous["state_ok"] and previous["matches"] < 2
                                      and stop in ("W", "B") and len(rows) == 1 and state["clean"])
            results.append(dict(text=text, steps=rows, **state))
            print("  ", text, state["filters"], state["success"], flush=True)
            save(folder / (name+".json"), results)
        browser.reload()
        last = results[-1]
        state = snapshot_score(browser, initial, turns[-1][1], last["stop"])
        last["reload_ok"] = state["state_ok"]
        last["success"] = last["success"] and state["state_ok"]
        save(folder / (name+".json"), results)
    return results


def tasks(ask, folder, sounds, slices):
    for alt in (False, True):
        for name in ("status", "combined"):
            utterances, target = SCENES[name]
            for source in ("text", "audio"):
                replay(ask, folder, sounds, f"{name}-{source}-{int(alt)}",
                       [(utterances[0][1], target)], slices, alt=alt, source=source)
    replay(ask, folder, sounds, "dialog", DIALOG, slices)
    replay(ask, folder, sounds, "dialog-alt", DIALOG, slices, alt=True)
    replay(ask, folder, sounds, "selective", DIALOG[:3], slices, selective=True)


def diagnostics(ask, folder, sounds, slices):
    rows = []
    for alt in (0, 1):
        frame = (folder / f"layout-{alt}.png").read_bytes()
        for source in ("text", "audio"):
            user = dict(instruction=STATUS) if source == "text" else dict(pcm=sounds[STATUS])
            row = query(ask, frame, reset=True, slices=slices, grammar=False, **user)
            rows.append(dict(alt=alt, source=source, **row))
            print("free", alt, source, repr(row["text"]), flush=True)
    save(folder / "free.json", rows)


def cache_check(ask, folder, sounds, slices, repeats=3, source="audio"):
    frames = [(folder / f"layout-{alt}.png").read_bytes() for alt in (0, 1)]
    modes = ["none", "vision", "kv"]
    rows = []
    for i in range(repeats):
        for mode in modes[i % 3:] + modes[:i % 3]:
            # Identical requests, then a different screenshot. No executed actions.
            for j, frame in enumerate([frames[0], frames[0], frames[1]]):
                user = dict(instruction=STATUS) if source == "text" else dict(pcm=sounds[STATUS])
                row = query(ask, frame, reset=j == 0, preview=True, cache=mode,
                            slices=slices, **user)
                rows.append(dict(repeat=i, cache=mode, sample=("cold", "same", "changed")[j], **row))
                print(i, mode, j, row["vision_hits"], row["cached_tokens"], row["request_ms"], row["text"], flush=True)
            save(folder / ("cache.json" if source == "audio" else "cache-text.json"), rows)


def live_blocks(seconds):
    with microphone(100, seconds) as blocks:
        for _ in range(seconds*10):
            block = blocks.get(timeout=3)
            if block is None:
                raise RuntimeError("Audio overrun")
            yield block


def paced(pcm):
    start = time.monotonic()
    size = 100 * BYTES_MS
    for i in range(0, len(pcm), size):
        time.sleep(max(0, start+(i+size)/(BYTES_MS*1000)-time.monotonic()))
        yield pcm[i:i+size].ljust(size, b"\0")


def stream(agent, blocks):
    """One running prediction and the newest unsent cumulative audio. Never click on previews."""
    start = time.monotonic()
    events = []
    revision = 0
    pending = active = None
    samples = bytearray()
    speaking = False
    quiet = 0

    def infer(version, final, audio):
        def current():
            return version == revision
        sent = round((time.monotonic()-start)*1000)
        if final:
            stop, rows = agent.turn(pcm=audio, current=current)
        else:
            rows = [agent.request(agent.browser.png(), preview=True, pcm=audio)]
            stop = "preview" if current() else "superseded"
        return dict(version=version, final=final, audio_ms=len(audio)//BYTES_MS, sent_ms=sent,
                    done_ms=round((time.monotonic()-start)*1000), stop=stop, rows=rows)

    with ThreadPoolExecutor(1) as pool:
        try:
            for block in blocks:
                if active and active.done():
                    event = active.result()
                    events.append(event)
                    if event["final"] and (event["stop"] != "interrupted" or
                                           any(r["outcome"] == "click" for r in event["rows"])):
                        # Do not replay an already committed instruction after a barge-in.
                        consumed = event["audio_ms"] * BYTES_MS
                        del samples[:consumed]
                        if pending:
                            pending = (pending[0], pending[1], pending[2][consumed:])
                    active = None
                if max(map(abs, array("h", block))) >= 800:
                    quiet = 0
                    if not speaking:
                        speaking = True
                        revision += 1
                        pending = None
                        events.append(dict(onset_ms=round((time.monotonic()-start)*1000), version=revision))
                elif speaking:
                    quiet += 1
                if speaking:
                    samples.extend(block)
                    if quiet == 6:
                        speaking = False
                        revision += 1
                        pending = (revision, True, bytes(samples))
                    elif not quiet and len(samples) >= 600*BYTES_MS:
                        revision += 1
                        pending = (revision, False, bytes(samples))
                if pending and not active:
                    active = pool.submit(infer, *pending)
                    pending = None
        finally:
            revision += 1  # Session closure revokes any in-flight click.
            if active:
                events.append(active.result())
    return events


def interruptions(ask, folder, sounds, slices, overlap=False):
    results = []
    cases = [("quick", PAID, 200), ("interrupt", PAID, 1450), ("cancel", CANCEL, 1450)]
    if overlap:
        cases = [("overlap", PAID, 550), ("stop", CANCEL, 550)]
    for name, second, gap in cases:
        audio = bytes(500*BYTES_MS) + sounds[MARCH] + bytes(gap*BYTES_MS) + sounds[second]
        with open_ledger() as browser:
            initial = browser.state()
            events = stream(Agent(ask, browser, slices), paced(audio + bytes(8500*BYTES_MS)))
            target = Case("") if second == CANCEL else DIALOG[1][1]
            finals = [r for r in events if r.get("final")]
            stop = finals[-1]["stop"] if finals else "no final"
            score = snapshot_score(browser, initial, target, stop)
            if second == CANCEL:
                score["success"] = (score["state_ok"] and stop in ("W", "B")
                                    and not any(r.get("outcome") == "click" for e in finals for r in e["rows"]))
            results.append(dict(name=name, gap_ms=gap, events=events, **score))
            save(folder / ("overlap.json" if overlap else "interruptions.json"), results)
            print(name, [(e["audio_ms"], e["stop"]) for e in events if "stop" in e], score, flush=True)


def named_controls(ask, folder, slices):
    rows = []
    for field, title in (("status", "Stato"), ("customer", "Cliente"), ("month", "Mese emissione")):
        phrase = f"Apri il menu {title}."
        pcm = synthesize(folder / f"{field}.wav", phrase)
        for alt in (False, True):
            for source in ("text", "audio"):
                with open_ledger(alt) as browser:
                    frame = browser.png()
                    user = dict(instruction=phrase) if source == "text" else dict(pcm=pcm)
                    row = query(ask, frame, reset=True, slices=slices, **user)
                    outcome = perform(browser, frame, row, set())
                    state = browser.state()
                    row.update(alt=alt, source=source, target=field, outcome=outcome,
                               hit=state["menu"] == field, menu=state["menu"], editor=state["editing"])
                    rows.append(row)
                    print(field, alt, source, row["text"], row["hit"], flush=True)
                    save(folder / "named.json", rows)


def archive(out):
    names = ["matrix", "free", "named", "dialog", "dialog-alt", "selective", "cache", "cache-text",
             "interruptions", "overlap"]
    names.extend(f"{task}-{source}-{alt}" for task in ("status", "combined")
                 for source in ("text", "audio") for alt in (0, 1))
    return {name: json.loads((out / (name + ".json")).read_text()) for name in names}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--suite", action="store_true")
    source.add_argument("--mic", action="store_true")
    parser.add_argument("--seconds", type=int, default=30)
    parser.add_argument("--slices", type=int, choices=(1, 4, 9), default=9)
    parser.add_argument("--clips-from", type=Path, help="Reuse synthetic WAVs from an omni_check suite")
    parser.add_argument("--output", type=Path, default=ROOT/"results/web"/("chat-"+secrets.token_hex(5)))
    parser.add_argument("--host", default=os.environ.get("OMNI_HOST", "qwendive-spark"))
    parser.set_defaults(smoke=False)
    args = parser.parse_args(argv)
    if not 1 <= args.seconds <= 60 or (args.clips_from and args.mic):
        parser.error("Use 1..60 seconds. --clips-from requires --suite.")
    out = args.output
    out.mkdir(parents=True)
    print(f"{out} · Caricamento MiniCPM-o sulla Spark", flush=True)
    if args.suite:
        sounds = audio_set(out, args.clips_from)
    with worker(args) as ask:
        if args.mic:
            with open_ledger() as browser:
                events = stream(Agent(ask, browser, args.slices), live_blocks(args.seconds))
                save(out/"live.json", dict(events=events, state=browser.state()))
            return
        matrix(ask, out, sounds)
        tasks(ask, out, sounds, args.slices)
        diagnostics(ask, out, sounds, args.slices)
        cache_check(ask, out, sounds, args.slices)
        cache_check(ask, out, sounds, args.slices, source="text")
        interruptions(ask, out, sounds, args.slices)
        interruptions(ask, out, sounds, args.slices, overlap=True)
        named_controls(ask, out, args.slices)
        save(out / "results.json", archive(out))


if __name__ == "__main__":
    main()
