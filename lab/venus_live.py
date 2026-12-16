"""Observe the local Northbank demo via native audio and video on the Spark."""
import argparse
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from lab.omni_check import load_wav, stream, summarize, timeline
from realtime.link import connect
from lab.web_check import ROOT, webkit

FIXTURE = (ROOT / "fixtures/venus/index.html").as_uri()
QUESTION = "What's the name of the first customer on the screen? Just say the name."


class Captions:
    def __init__(self, view, seconds, live):
        self.view = view
        self.seconds = seconds
        self.label = "Microfono attivo" if live else "Audio sintetico"
        self.text = ""
        self.new_turn = True

    def __call__(self, index, reply):
        fragment = "".join(c if c.isprintable() else " " for c in reply["text"])
        if fragment.strip():
            self.text = ("" if self.new_turn else self.text) + fragment
            self.new_turn = False
            self.view.request("CAPTION " + self.text.strip()[-180:])
        if reply["end"]:
            self.new_turn = True
        remaining = max(0, self.seconds - index)
        mode = "Quiete" if reply["held"] else "Ascolto" if reply["listen"] else "Risposta"
        self.view.request(f"TITLE Venus   /   {self.label}   ·   {mode}   ·   {index} blocchi   ·   {remaining // 60}:{remaining % 60:02d}")


def wait_for_start(view):
    view.request("TITLE Venus   /   Microfono spento")
    view.request("CAPTION Solo voce e immagini del gestionale di prova alla Spark. "
                 "Avvia il microfono e prova “Who is the first customer?”")
    view.request("ARM")
    until = time.monotonic() + 600
    while time.monotonic() < until:
        if view.request("STARTED") == "YES":
            return
        time.sleep(.2)
    raise TimeoutError("Avvio scaduto dopo 10 minuti. Microfono spento.")


def synthetic(directory):
    wav = directory / "question.wav"
    subprocess.run(["say", "-v", "Samantha", "-r", "160", "-o", str(wav),
                    "--file-format=WAVE", "--data-format=LEI16@16000", QUESTION], check=True)
    return timeline([(500, QUESTION)], {QUESTION: load_wav(wav)})[0]


def run(args):
    pcm = None if args.mic else synthetic(args.output)
    if pcm:
        args.seconds = len(pcm) // 32000
    with webkit(f"{FIXTURE}?seed=0&run={secrets.token_hex(8)}", 880, 560) as view:
        if args.mic:
            print("Premi Avvia microfono nella finestra Venus. Parla in inglese. Termina per uscire.")
            wait_for_start(view)
        view.request("TITLE Connessione alla Spark   ·   Microfono spento")
        view.request("CAPTION Al primo avvio il caricamento può richiedere due minuti.")
        with connect() as link:
            if link.rate != 16000 or link.block_ms != 1000:
                raise RuntimeError("Il replay richiede PCM 16 kHz a blocchi di un secondo")
            link.start()
            captions = Captions(view, args.seconds, args.mic)
            view.request("CAPTION Try “Watch the first row. Tell me the new name only when it changes.”")
            with open(os.devnull, "w") as trace:
                rows = stream(view, link.push, args, 1000, pcm, trace, observe=captions)
            print(summarize(rows, 1000))
            if not args.mic:
                print("Venus", captions.text)
                if "olivia green" not in captions.text.lower():
                    raise RuntimeError("Il modello non ha identificato il primo nome.")
            view.request("TITLE Venus   /   Sessione conclusa   ·   Microfono spento")
            time.sleep(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Synthetic English speech only")
    parser.add_argument("--seconds", type=int, default=180, choices=range(1,181), metavar="1..180")
    args = parser.parse_args()
    args.mic = not args.check
    try:
        with tempfile.TemporaryDirectory(prefix="venus-") as directory:
            args.output = Path(directory)
            run(args)
    except (KeyboardInterrupt, EOFError, BrokenPipeError):
        print("\nSessione interrotta. Microfono spento.")
        return 1 if args.check else 0
    except Exception as error:
        print(f"Sessione interrotta · {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
