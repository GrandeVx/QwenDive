"""Test finalized speech at click boundaries or replay synthetic Italian speech."""
import argparse
import json
import secrets
import subprocess
import wave
from pathlib import Path

from lab.continuous import Controller, ROOT, Session, run as replay_session, spark, webkit
from lab.web_check import pixels


def voice(output, case):
    phrases = [("Mostrami le attività urgenti.", 5), ("Segnale tutte come completate.", 3.1),
               ("Ah, che bella questa schermata.", 2.2), ("Poi vai nelle camere e mostrami quelle da pulire.", 1)]
    if case == "voice-notes":
        phrases = [("Segnati il nome della terza persona.", 3), ("Sposta la nota in basso a sinistra.", 3),
                   ("Cancella il nome da lì sopra.", 1)]
        output = output/case
        output.mkdir()
    wav = output/"hotel.wav"
    with wave.open(str(wav), "wb") as out:
        out.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        for i, (phrase, gap) in enumerate(phrases):
            part = output/f"clip-{i}.wav"
            subprocess.run(["say", "-v", "Alice", "-r", "165", "-o", str(part),
                            "--file-format=WAVE", "--data-format=LEI16@16000", phrase], check=True)
            with wave.open(str(part)) as src:
                out.writeframes(src.readframes(src.getnframes()))
            out.writeframes(bytes(int(32000*gap)))
    args = argparse.Namespace(wav=wav, mic=False, app="hotel", dialogue=True, early=False, seed=73,
                              isolated=False, native=False, images=3, preview_ms=480, prefill=True, output=output/"audio")
    events, state = replay_session(args)
    ops = [e["operation"] for e in events if e["kind"] == "plan"]
    stops = [e["result"] for e in events if e["kind"] == "stop"]
    if case == "voice-notes":
        plans = [e for e in events if e["kind"] == "plan"]
        ok = (ops == ["NOTE", "MOVE", "ERASE"] and plans[0].get("text") == "Andrea Galli"
              and plans[1]["point"][0] < 500 < plans[1]["point"][1] and not state["changes"]
              and not any(e["kind"] == "click" for e in events))
        return dict(case=case, passed=ok, operations=ops, elapsed_ms=events[-1]["ms"])
    edits = sorted((c["page"], item["i"], c["to"]) for c in state["changes"] for item in c["items"])
    ok = (edits == [(2, 0, 1), (2, 1, 1), (2, 4, 1)] and ops == ["DO", "DO", "KEEP", "ADD"]
          and stops == ["F", "F", "F"] and state["page"] == 1 and state["matches"] == 3
          and state["filters"][1] == [None, 0] and not state["open_editor"] and not state["selected"])
    return dict(case="voice", passed=ok, operations=ops, stops=stops, elapsed_ms=events[-1]["ms"], observed=state)


def run(case):
    app = "invoices" if case == "batch" else "hotel"
    url = (ROOT/f"fixtures/{app}/index.html").as_uri() + f"?seed=73&run={secrets.token_hex(8)}"
    args = argparse.Namespace(dialogue=True, early=False, mic=False)
    inserts = {
        "queue": {3: "Ah, che bella questa schermata.", 4: "Poi vai nelle camere e mostrami quelle da pulire."},
        "stop": {1: "Fermati subito!"},
    }.get(case, {})
    with spark(3) as link, webkit(url, 1120, 740) as browser:
        before = browser.state()
        session = Session()
        session.done = True
        controller = Controller(browser, link, session, args)
        clicks = 0
        log = session.log

        def inject(kind, **fields):
            nonlocal clicks
            log(kind, **fields)
            if kind == "plan":
                print("Planned", fields["operation"], controller.tasks, flush=True)
            if kind == "click":
                clicks += 1
                if clicks in inserts:
                    session.publish("activity")
                    session.publish("final", inserts[clicks])

        session.log = inject

        def say(*phrases):
            session.publish("activity")
            controller.listen()
            for phrase in phrases:
                session.publish("final", phrase)
            controller.run()

        if case == "notes":
            png = browser.png()
            say("Segnati un secondo il nome della terza persona.")
            third = before["data"][0][2]["name"]
            first = before["data"][0][0]["name"]
            noted = controller.notes.get(1, {}).get("text") == third
            say("Sposta la nota in basso a sinistra.")
            x, y = controller.notes.get(1, {}).get("point", [500, 500])
            say("Segnati anche il nome della prima persona.")
            both = noted and controller.notes.get(2, {}).get("text") == first
            say(f"Cancella la nota con il nome {first}.")
            kept = list(controller.notes) == [1] and controller.notes[1]["text"] == third
            say("Cancella il nome da lì sopra.")
            untouched = pixels(browser.png()) == pixels(png) and browser.state() == before
        elif case == "clarify":
            say("Uh vai in registro.")
            navigation = browser.state()["page"] == 3
            say("Ok, ora vai in camera.")
            navigation &= browser.state()["page"] == 1
            prior = clicks
            say("Fi see.", "Il numero 3 devono essere pronti.")
            say("Continua.")
            waited = bool(controller.clarification and clicks == prior)
            say("La 103 e la 203.")
        elif case == "resume":
            # Recreate the lost selection before handing control to the model.
            for point in [(81, 277), (98, 175), (838, 248), (838, 375), (1042, 113)]:
                browser.click(*point)
            view = browser.state()
            if view["filters"][1] != [1, None] or view["selected"]:
                raise RuntimeError("Unexpected starting view for retry")
            controller.tasks = ["Imposta lo stato delle camere 103 e 203 su Pronta."]
            controller.finish("B")
            say("Ah interessante.")
            waited = clicks == 0
            say("Continua.")
        elif case == "batch":
            say("Mostrami tutte le fatture di gennaio.")
            say("Adesso segnale tutte come pagate.")
        else:
            say("Mostrami le attività urgenti.")
            if case == "queue":
                say("Segnale tutte come completate.")
        end = browser.state()
        browser.reload()
        state = browser.state()
    events = session.events
    ops = [e["operation"] for e in events if e["kind"] == "plan"]
    stops = [e["result"] for e in events if e["kind"] == "stop"]
    if case == "notes":
        ok = (both and kept and x < 500 and y > 500 and not controller.notes and untouched
              and not clicks and ops == ["NOTE", "MOVE", "NOTE", "ERASE", "ERASE"])
    elif case in ("clarify", "resume"):
        expected = before["data"]
        for room in expected[1]:
            if room["room"] in (103, 203):
                room["state"] = 1
        edits = sorted((c["page"], item["i"], c["to"]) for c in state["changes"] for item in c["items"])
        ok = waited and state["data"] == expected and edits == [(1, 2, 1), (1, 5, 1)]
        if case == "resume":
            ok &= ops == ["KEEP", "RESUME"] and stops == ["B", "F"]
        else:
            ok &= navigation and "ASK" in ops and stops == ["F", "F", "F"]
    elif case == "batch":
        ids = {x["id"] for x in before["invoices"] if x["date"].startswith("2026-01") and x["status"] != "Pagata"}
        expected = [dict(x, status="Pagata") if x["id"] in ids else x for x in before["invoices"]]
        ok = (state["invoices"] == expected and len(state["changes"]) == len(ids)
              and {x["id"] for x in state["changes"]} == ids and stops == ["F","F"]
              and state["filters"]["month"] == "2026-01" and not end["menu"])
    elif case == "stop":
        ok = (clicks == 1 and ops == ["DO", "STOP"] and stops == ["cancelled"]
              and state["data"] == before["data"] and not state["changes"])
    else:
        expected = before["data"]
        for item in expected[2]:
            if item["facet"] == 0:
                item["state"] = 1
        ok = (state["data"] == expected and state["page"] == 1 and state["filters"][1] == [None, 0]
              and ops == ["DO", "DO", "KEEP", "ADD"] and stops == ["F", "F", "F"])
    return dict(case=case, passed=bool(ok and not end["editing"]), operations=ops, stops=stops, clicks=clicks,
                changes=state["changes"], filters=state["filters"], elapsed_ms=events[-1]["ms"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", choices=["batch", "queue", "stop", "voice", "clarify", "resume", "notes", "voice-notes"],
                        nargs="+", default=["queue", "stop", "batch"])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    rows = []
    for case in args.cases:
        row = voice(args.output, case) if case.startswith("voice") else run(case)
        rows.append(row)
        print("RESULT", row, flush=True)
        (args.output/"report.json").write_text(json.dumps(rows, indent=2)+"\n")
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
