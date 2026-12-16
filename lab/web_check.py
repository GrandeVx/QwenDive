"""Run a screenshot-only agent on the local accounts fixture."""

import argparse
import base64
import hashlib
import io
import json
import os
import secrets
import select
import subprocess
import time
from contextlib import contextmanager, suppress
from pathlib import Path

from PIL import Image

from lab.safari_fixture import safari
from lab.visual_agent import next_action, parse_action, split_intent, verify_completion, verify_condition


ROOT = Path(__file__).resolve().parent.parent
FIXTURE = (ROOT / "fixtures/accounts/index.html").as_uri()


class WebKit:
    def __init__(self, process):
        self.process = process

    def request(self, command=None):
        # One small command in flight. Bound the entire reply, including partial lines.
        if command:
            self.process.stdin.write((command + "\n").encode())
        deadline = time.monotonic() + 30
        pipe = self.process.stdout
        data = bytearray()
        while not data.endswith(b"\n"):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
                self.process.kill()  # A late reply could be mistaken for the next command's.
                raise TimeoutError(f"WebKit timed out on {command or 'startup'}")
            chunk = os.read(pipe.fileno(), 65536)
            if not chunk:
                raise EOFError("WebKit closed its output")
            data.extend(chunk)
        reply = data[:-1].decode()
        if reply.startswith("ERROR "):
            raise RuntimeError(reply)
        return reply

    def png(self):
        return base64.b64decode(self.request("PNG"), validate=True)

    def size(self):
        return tuple(json.loads(self.request("SIZE")))

    def state(self):
        return json.loads(self.request("STATE"))

    def click(self, x, y):
        if self.request(f"CLICK {x} {y}") != "OK":
            raise RuntimeError("WebKit click failed")

    def reload(self):
        if self.request("RELOAD") != "OK":
            raise RuntimeError("WebKit reload failed")


@contextmanager
def webkit(url, width, height):
    env = os.environ.copy()
    env.pop("SDKROOT", None)
    args = ["swift", str(ROOT / "mac/web_fixture.swift"), url, str(width), str(height)]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          bufsize=0, env=env) as process:
        try:
            browser = WebKit(process)
            if browser.request() != "READY":
                raise RuntimeError("WebKit failed to start")
            yield browser
        finally:
            with suppress(BrokenPipeError):
                process.stdin.write(b"QUIT\n")
            process.stdin.close()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()


def evaluate(before, after, name, status):
    matches = [a for a in before["accounts"] if a["name"] == name]
    if len(matches) != 1:
        return False
    target = matches[0]
    if target["status"] == status:
        return before == after
    change = {"id": target["id"], "from": target["status"], "to": status}
    expected = [dict(a, status=status) if a is target else a for a in before["accounts"]]
    return after["accounts"] == expected and after["changes"] == before["changes"] + [change]


def pixels(png):
    # PNG encoders can vary metadata between otherwise identical captures.
    with Image.open(io.BytesIO(png), formats=["PNG"]) as image:
        return image.size, image.convert("RGBA").tobytes()


def act(browser, args, goal, trace, summary, *, current=lambda: True):
    memory = getattr(args, "memory", False)
    verify = getattr(args, "verify", False)
    criteria = getattr(args, "criteria", [])
    history = []
    last_actions = []
    frames = []
    outcomes = []
    for step in range(1, args.steps + 1):
        time.sleep(0.25)
        if not current():
            return "interrupted"
        width, height = browser.size()
        if not all(type(n) is int and n > 0 for n in (width, height)):
            raise ValueError("Invalid viewport")
        png = browser.png()
        filename = f"{step:02}.png"
        (args.output / filename).write_bytes(png)
        row = dict(step=step, image=filename, viewport=[width, height], action=None)
        summary["steps"] = step
        start = time.monotonic()
        try:
            options = {"check_first": True} if getattr(args, "check_first", False) else {}
            if memory:
                size, rgba = pixels(png)
                screen = f"{size[0]}x{size[1]}-{hashlib.sha256(rgba).hexdigest()[:16]}"
                row["screen"] = screen
                screens = [frame for frame, _ in frames]
                if screens:
                    outcome = ("unchanged" if screen == screens[-1] else
                               "revisited" if screen in screens else "changed")
                    row["previous_outcome"] = outcome
                    outcomes = [*outcomes[-4:], f"{screens[-1]} {history[-1]} -> {outcome}"]
            recent = history[-5:]
            if memory and frames and screen in screens:
                recent = outcomes
                options["context"] = (f"Current screen: {screen}. Identical IDs mean identical pixels. "
                                      "Avoid clicks already tried on this screen. Reconsider the "
                                      "visible controls or reply B if no safe alternative exists.")
            if getattr(args, "intent", False):
                options["intent"] = True
            if verify:
                row["verifier"] = verify_completion(png, goal, args.max_edge)
            action = "F" if row.get("verifier") == "Y" else next_action(
                png, goal, recent, args.max_edge, **options)
            if options.get("intent"):
                row["reply"] = action
                action, row["intent"] = split_intent(action)
            row["action"] = action
            kind, x, y = parse_action(action)
            if kind in ("F", "B") and not verify and getattr(args, "view_only", False) and current():
                checks = []
                for criterion in criteria:
                    if not current():
                        return "interrupted"
                    checks.append(verify_condition(png, criterion, args.max_edge))
                row["criteria_checks"] = checks
                if not current():
                    return "interrupted"
                row["verifier"] = "N" if "N" in checks else verify_completion(png, goal, args.max_edge)
                if kind == "B" and row["verifier"] == "Y":
                    row["original_action"] = action
                    action = kind = row["action"] = "F"
            # The independent verdict covers this exact frame, including a proposed F.
            blocked = kind == "F" and row.get("verifier") == "N"
            if kind == "C":
                pixel = [min(n - 1, v * n // 1000) for v, n in ((x, width), (y, height))]
                blocked = memory and (screen, pixel) in frames
                if not blocked:
                    row["pixel"] = pixel
            if blocked:
                row["original_action"] = action
                action = kind = row["action"] = "B"
        finally:
            row["ms"] = round((time.monotonic() - start) * 1000)
            if not current():
                row["interrupted"] = True
            print(json.dumps(row), file=trace, flush=True)
        if row.get("interrupted"):
            return "interrupted"
        label = f" · {row['intent']}" if row.get("intent") else ""
        print(f"{step}: {action}{label} ({row['ms']} ms)", flush=True)
        if kind in ("F", "B"):
            return kind
        if not memory and last_actions == [action, action]:
            return "repeat"
        last_actions = [*last_actions[-1:], action]
        history = [*history[-4:], row.get("reply", action)]
        if memory:
            frames = [*frames[-4:], (screen, row.get("pixel"))]
        if kind == "C":
            if browser.size() != (width, height) or pixels(browser.png()) != pixels(png):
                return "stale"
            if not current():
                return "interrupted"
            browser.click(*row["pixel"])
            summary.setdefault("clicks", []).append(row.get("reply", action))
    return "limit"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("webkit", "safari"), default="safari")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--max-edge", type=int, default=1280)
    parser.add_argument("--width", type=int, default=1120)
    parser.add_argument("--height", type=int, default=740)
    parser.add_argument("--steps", type=int, default=10)
    parser.add_argument("--check-first", action="store_true", help="Ask the model to check for existing completion first")
    parser.add_argument("--intent", action="store_true", help="Have Qwen name each click target before the point")
    parser.add_argument("--memory", action="store_true", help="Track visual outcomes and stop duplicate clicks")
    parser.add_argument("--verify", action="store_true", help="Independently check visible completion before each action")
    parser.add_argument("--name", default="Mario Rossi")
    parser.add_argument("--status", default="Da pagare")
    args = parser.parse_args(argv)
    if min(args.width, args.height, args.max_edge, args.steps) < 1:
        parser.error("dimensions and step limit must be positive")
    try:
        args.output.mkdir(parents=True)
    except FileExistsError:
        parser.error(f"output already exists: {args.output}")

    url = f"{FIXTURE}?seed={args.seed}&run={secrets.token_hex(16)}"
    goal = f"Modifica l’account di {args.name} segnandolo come «{args.status}»."
    summary = dict(browser=args.browser, seed=args.seed, goal=goal, max_edge=args.max_edge,
                   check_first=args.check_first, steps=0, stop="error", model_completed=False, state_ok=False)
    if args.intent:
        summary["intent"] = True
    if args.memory or args.verify:
        summary.update(memory=args.memory, verify=args.verify)
    launch = safari if args.browser == "safari" else webkit
    try:
        with launch(url, args.width, args.height) as browser:
            summary["before"] = browser.state()
            with (args.output / "trace.jsonl").open("x") as trace:
                try:
                    summary["stop"] = act(browser, args, goal, trace, summary)
                    summary["model_completed"] = summary["stop"] == "F"
                except Exception as error:
                    summary["error"] = str(error)
            time.sleep(0.25)
            browser.reload()
            summary["after"] = browser.state()
            summary["state_ok"] = evaluate(summary["before"], summary["after"],
                                           args.name, args.status)
    except Exception as error:
        summary.setdefault("error", str(error))
    if "error" in summary:
        print(f"Error: {summary['error']}")
    (args.output / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(f"stop={summary['stop']} model_completed={summary['model_completed']} "
          f"state_ok={summary['state_ok']} {args.output}")
    return 0 if summary["model_completed"] and summary["state_ok"] and "error" not in summary else 1


if __name__ == "__main__":
    raise SystemExit(main())
