"""Replay finalized speech against two fictional apps, without STT timing variation."""
import argparse
import json
import secrets
from pathlib import Path

from lab import invoice_check
from lab import web_check
from lab.continuous import Controller, Session, spark


CASES = {
    "merged": (("Mostrami le fatture da pagare per marzo, anzi no, quelle pagate.",),
               invoice_check.Case("", status="Pagata", month="2026-03")),
    "month": (("Mostrami le fatture scadute di febbraio, no volevo dire gennaio.",),
              invoice_check.Case("", status="Scaduta", month="2026-01")),
    "customer": (("Mostrami le fatture di Casa Lario di febbraio. Anzi di Lario Casa.",),
                 invoice_check.Case("", customer="Lario Casa", month="2026-02")),
    "followup": (("Mostrami le fatture di febbraio.", "Solo quelle da pagare."),
                 invoice_check.Case("", status="Da pagare", month="2026-02")),
    "reset": (("Mostrami le fatture di gennaio.", "Azzera i filtri.", "Mostrami solo quelle pagate."),
              invoice_check.Case("", status="Pagata")),
    "cancel": (("Mostrami le fatture di febbraio, anzi lascia perdere.",), invoice_check.Case("")),
    "account": (("Metti l'account di Mario Russo da pagare. Scusa, intendevo Mario Rossi.",),
                ("Mario Rossi", "Da pagare")),
}


def run(name, focus):
    phrases, expected = CASES[name]
    account = isinstance(expected, tuple)
    fixture = web_check.FIXTURE if account else invoice_check.FIXTURE
    layout = "&layout=alt" if name in ("month", "followup") else ""
    url = f"{fixture}?seed=73&run={secrets.token_hex(8)}{layout}"
    with spark(3) as link, web_check.webkit(url, 1120, 740) as browser:
        before = browser.state()
        session = Session()
        session.done = True
        args = argparse.Namespace(early=False, mic=False, focus=focus)
        controller = Controller(browser, link, session, args)
        for phrase in phrases:
            session.publish("activity")
            controller.listen()
            session.publish("final", phrase)
            controller.run()
        end = browser.state()
        browser.reload()
        after = browser.state()
    # State and expected values never enter the controller or the model.
    stops = [e["result"] for e in session.events if e["kind"] == "stop"]
    clicks = [e for e in session.events if e["kind"] == "click"]
    if account:
        state_ok = web_check.evaluate(before, after, *expected)
    else:
        state_ok = invoice_check.evaluate(expected, before, after) and not end["menu"] and not end["editing"]
    if name == "cancel":
        passed = state_ok and not clicks and stops == ["B"]
    else:
        passed = state_ok and stops == ["F"] * len(phrases)
    return dict(case=name, focus=focus, passed=passed, state_ok=state_ok, stops=stops,
                filters=after.get("filters"), changes=after["changes"], clicks=len(clicks),
                goals=[e["goal"] for e in session.events if "goal" in e],
                actions=[e["reply"] for e in session.events if e["kind"] == "prediction"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cases", nargs="+", choices=CASES, default=list(CASES))
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    results = []
    for i, name in enumerate(args.cases):
        for focus in ([False, True] if i % 2 == 0 else [True, False]):
            row = run(name, focus)
            results.append(row)
            print("RESULT", name, focus, row["passed"], row["goals"], row["filters"], flush=True)
            (args.output/"report.json").write_text(json.dumps(results, ensure_ascii=False, indent=2)+"\n")
    return 0 if all(row["passed"] for row in results if row["focus"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
