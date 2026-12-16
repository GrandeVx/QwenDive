"""Run visual tasks against a fresh, fictional invoice ledger on macOS."""

import argparse
from copy import copy
import json
import secrets
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from lab.web_check import ROOT, act, safari, webkit

FIXTURE = (ROOT / "fixtures/invoices/index.html").as_uri()


@dataclass(frozen=True)
class Case:
    goal: str
    customer: str = ""
    status: str = ""
    month: str = ""
    pay: Optional[str] = None
    descending: bool = False


CASES = {
    "status": Case("Mostrami solo le fatture scadute.", status="Scaduta"),
    "sort": Case("Mostrami solo le fatture da pagare in ordine di importo dal più alto al più basso.",
                 status="Da pagare", descending=True),
    "combined": Case("Mostrami solo le fatture scadute di Studio Aurora emesse a marzo 2026.",
                     "Studio Aurora", "Scaduta", "2026-03"),
    "empty": Case("Mostrami solo le fatture pagate di Aurora Studio emesse a marzo 2026.",
                  "Aurora Studio", "Pagata", "2026-03"),
    "edit": Case("Segna come pagata la fattura FT-2026-011 di Studio Aurora.", pay="FT-2026-011"),
    "already": Case("Assicurati che la fattura FT-2026-031 di Studio Aurora risulti pagata. "
                    "Se è già pagata, lascia tutto invariato.", pay="FT-2026-031"),
    "reconcile": Case("Segna come pagata soltanto la fattura scaduta di Studio Aurora "
                      "emessa a marzo 2026.", pay="FT-2026-025"),
}


def evaluate(case, before, after):
    """Check all records and the entire write log, independently of the model."""
    rows = before["invoices"]
    audit = before["changes"]
    if case.pay:
        targets = [row for row in rows if row["id"] == case.pay]
        if len(targets) != 1:
            return False
        target = targets[0]
        if target["status"] != "Pagata":
            audit = audit + [{"id": case.pay, "from": target["status"], "to": "Pagata"}]
            rows = [dict(r, status="Pagata") if r is target else r for r in rows]
    if after["invoices"] != rows or after["changes"] != audit:
        return False
    if case.pay:
        return True
    filters = dict(customer=case.customer, status=case.status, month=case.month)
    expected = [r["id"] for r in rows if (not case.customer or r["customer"] == case.customer)
                and (not case.status or r["status"] == case.status) and r["date"].startswith(case.month)]
    if case.descending:
        amounts = {r["id"]: r["amount"] for r in rows}
        expected.sort(key=amounts.get, reverse=True)
        if after["filteredIds"] != expected or after["page"] != 1:
            return False
    return (after["filters"] == filters and not after["query"]
            and sorted(after["filteredIds"]) == sorted(expected)
            and bool(after["visibleIds"]) == bool(expected)
            and set(after["visibleIds"]).issubset(expected))


def run(args, name):
    task = CASES.get(name)
    args.output.mkdir(parents=True)
    summary = dict(browser=args.browser, seed=args.seed, case=name, memory=args.memory, intent=args.intent,
                   verify=args.verify, check_first=args.check_first, max_edge=args.max_edge,
                   steps=0, stop="error", model_completed=False, state_ok=None)
    launch = safari if args.browser == "safari" else webkit
    url = f"{FIXTURE}?seed={args.seed}&run={secrets.token_hex(16)}"
    try:
        with launch(url, args.width, args.height) as browser:
            goal = task.goal if task else args.goal
            if args.voice:
                goal = subprocess.check_output(["swift", str(ROOT / "mac/dictate.swift")],
                                               text=True).strip()
            if not goal or not goal.strip():
                raise ValueError("Missing goal")
            print(f"[{name}] {goal}", flush=True)
            summary["goal"] = goal
            summary["before"] = browser.state()
            with (args.output / "trace.jsonl").open("x") as trace:
                start = time.monotonic()
                try:
                    summary["stop"] = act(browser, args, goal, trace, summary)
                    summary["model_completed"] = summary["stop"] == "F"
                except Exception as error:
                    summary["error"] = str(error)
                summary["elapsed_ms"] = round((time.monotonic() - start) * 1000)
            time.sleep(0.25)
            (args.output / "final.png").write_bytes(browser.png())
            end = browser.state()
            summary["open_editor"] = end["editing"]
            summary["open_menu"] = end["menu"]
            browser.reload()
            after = summary["after"] = browser.state()
            print(f"Filtri {after['filters']} · {len(after['filteredIds'])} fatture · modifiche {after['changes']}")
            if task:
                summary["state_ok"] = (not end["editing"] and not end["menu"]
                                       and evaluate(task, summary["before"], end)
                                       and evaluate(task, summary["before"], after))
            elif args.voice:
                time.sleep(5)
    except Exception as error:
        summary.setdefault("error", str(error))
    if "error" in summary:
        print(f"Error: {summary['error']}")
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(f"stop={summary['stop']} state_ok={summary['state_ok']} {args.output}", flush=True)
    if "error" in summary:
        return None
    return summary["model_completed"] and summary["state_ok"] is not False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--case", choices=CASES, default="combined")
    source.add_argument("--suite", action="store_true")
    source.add_argument("--voice", action="store_true", help="Review system dictation in a Mac dialog")
    source.add_argument("--goal", help="Free goal, manual scoring")
    parser.add_argument("--browser", choices=("webkit", "safari"), default="webkit")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--width", type=int, default=1200)
    parser.add_argument("--height", type=int, default=780)
    parser.add_argument("--max-edge", type=int, default=1280)
    parser.add_argument("--steps", type=int, default=14)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--intent", action="store_true")
    parser.add_argument("--verify", action="store_true")
    parser.add_argument("--no-memory", dest="memory", action="store_false")
    parser.add_argument("--no-check-first", dest="check_first", action="store_false")
    args = parser.parse_args(argv)
    if min(args.width, args.height, args.max_edge, args.steps) < 1:
        parser.error("dimensions and step limit must be positive")
    args.output = args.output or ROOT / "results/web" / ("invoices-" + secrets.token_hex(5))
    if args.output.exists():
        parser.error(f"output already exists: {args.output}")
    if args.suite:
        args.output.mkdir(parents=True)
        results = []
        for name in CASES:
            trial = copy(args)
            trial.output = args.output / name
            result = run(trial, name)
            if result is None:
                return 1
            results.append(result)
        print(f"{sum(results)}/{len(results)} passed")
        return int(not all(results))
    name = "manual" if args.voice or args.goal is not None else args.case
    return int(not run(args, name))


if __name__ == "__main__":
    raise SystemExit(main())
