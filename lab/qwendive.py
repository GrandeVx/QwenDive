"""Headless visual action benchmark. No actions are executed."""
import argparse
import base64
import io
import json
import math
import os
import random
import re
import time
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont

COORD = r"(?:1000|[0-9]{1,3})"
CLICK = rf"W|C {COORD} {COORD}"
COMPACT = r"W|[0-9]{4}"
COMPACT_GRAMMAR = 'start: "W" | /[0-9]{4}/'
PERCENT = r"W|[0-9]{2} [0-9]{2}"
PERCENT_GRAMMAR = 'start: "W" | /[0-9]{2} [0-9]{2}/'
PRESENCE = "W|C"
PRESENCE_GRAMMAR = 'start: "W" | "C"'
CLICK_GRAMMAR = PRESENCE_GRAMMAR + ' " " coord " " coord\ncoord: /[0-9]{1,3}|1000/'


@dataclass
class Scene:
    png: bytes
    box: Optional[tuple[int, int, int, int]]
    size: Optional[tuple[int, int]] = None
    label: str = "Continua"
    image: Optional[str] = None


def load_manifest(path, size):
    items = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(items, list) or not items:
        raise ValueError("expected a nonempty JSON array")
    root = path.parent.resolve()
    scenes = []
    for i, item in enumerate(items):
        if not isinstance(item, dict) or not {"image", "label", "box"} <= item.keys():
            raise ValueError(f"item {i}: expected image, label and box")
        name, label, box = item["image"], item["label"], item["box"]
        if not isinstance(name, str) or not name.strip() or Path(name).is_absolute():
            raise ValueError(f"item {i}: expected a relative image path")
        if not isinstance(label, str) or not label.strip():
            raise ValueError(f"item {i}: expected a nonempty label")
        image_path = (root / name).resolve()
        if root not in image_path.parents or not image_path.is_file():
            raise ValueError(f"item {i}: expected an image file under the manifest directory")
        with Image.open(image_path, formats=("PNG", "JPEG")) as image:
            w, h = image.size
            scale = min(size[0] / w, size[1] / h)
            resized = (max(1, round(w * scale)), max(1, round(h * scale)))
            if box is not None:
                if (not isinstance(box, list) or len(box) != 4 or not all(type(v) is int for v in box)
                        or not (0 <= box[0] <= box[2] < w and 0 <= box[1] <= box[3] < h)):
                    raise ValueError(f"item {i}: expected an inclusive in-bounds box or null")
                # Scale the outer edges of the inclusive pixel rectangle.
                rw, rh = resized
                box = (box[0] * rw // w, box[1] * rh // h,
                       ((box[2] + 1) * rw - 1) // w, ((box[3] + 1) * rh - 1) // h)
            buffer = io.BytesIO()
            image.convert("RGB").resize(resized, Image.Resampling.LANCZOS).save(buffer, "PNG")
            scenes.append(Scene(buffer.getvalue(), box, resized, label, Path(name).name))
    return scenes


def render(size, seed, dense=False):
    rng = random.Random(seed)
    w, h = size
    image = Image.new("RGB", size, "#eff3fa")
    draw = ImageDraw.Draw(image)
    labels = ["Annulla", "Indietro", "Chiudi", rng.choice(["Continua", "Salta"])]
    unit = min(w // 20, h // 10)
    if dense:
        draw.text((unit, unit), "Continua", "#172b50", font=ImageFont.load_default(size=unit),
                  anchor="lm")
        unit //= 2
        labels.extend(["Continui", "Continuo", "Conferma", "Controlla", "Contatta", "Condividi",
                       "Avanti", "Apri", "Salva", "Modifica", "Ripeti", "Esci"])
    font = ImageFont.load_default(size=unit)
    rng.shuffle(labels)
    target = None
    for i, label in enumerate(labels):
        if dense:
            x = (2 * (i % 4) + 1) * w // 8 - 3 * unit
            y = (2 * (i // 4) + 3) * h // 10 - unit
        else:
            x = i % 2 * (w // 2) + rng.randint(unit, w // 2 - 7 * unit)
            y = i // 2 * (h // 2) + rng.randint(unit, h // 2 - 3 * unit)
        box = (x, y, x + 6 * unit - 1, y + 2 * unit - 1)
        draw.rectangle(box, fill="#204bbc")
        draw.text((x + 3 * unit, y + unit), label, "white", font=font, anchor="mm")
        if label == "Continua":
            target = box
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return Scene(buffer.getvalue(), target, size)


def score(reply, box, size, presence, compact=False, percent=False):
    short = compact or percent
    action = reply if short else reply.strip()
    pattern = PRESENCE if presence else CLICK
    if short:
        pattern = COMPACT if compact else r"W|[0-9]{2} ?[0-9]{2}"
    if not re.fullmatch(pattern, action):
        return "invalid"
    if action == "W":
        return "idle" if box is None else "miss"
    if box is None:
        return "false_positive"
    if presence:
        return "hit"
    coords = (action[:2], action[-2:]) if short else action.split()[1:]
    limit = 99 if short else 1000
    px, py = (round(int(v) * (d - 1) / limit) for v, d in zip(coords, size))
    left, top, right, bottom = box
    return "hit" if left <= px <= right and top <= py <= bottom else "miss"


def payload(args, scene):
    presence = args.mode == "presence"
    label = json.dumps(scene.label, ensure_ascii=False)
    prompt = f"If there is no button labeled {label}, reply W. Otherwise reply "
    if args.strict_prompt:
        prompt = (f"Only count a clickable button whose entire label is exactly {label}. "
                  'Ignore headings, plain text, and similar spellings. If uncertain, reply W. ' + prompt)
    if presence:
        pattern, grammar, tokens = PRESENCE, PRESENCE_GRAMMAR, 1
        prompt += "C."
    elif args.percent:
        pattern, grammar, tokens = PERCENT, PERCENT_GRAMMAR, 5
        prompt += ("with the button center’s horizontal and vertical percentages from the left and top "
                   "as two zero-padded two-digit numbers (00–99) separated by one space, no symbols.")
    elif args.compact:
        pattern, grammar, tokens = COMPACT, COMPACT_GRAMMAR, 4
        prompt += ("XXYY for the button center, exactly four digits without separators or prefix. "
                   "Use two digits per axis normalized from 00 to 99, X left to right, Y top to bottom.")
    else:
        pattern, grammar, tokens = CLICK, CLICK_GRAMMAR, 12
        prompt += ("C x y with the center of that button as integers normalized from "
                   "0 to 1000, x left to right, y top to bottom.")
    url = "data:image/png;base64," + base64.b64encode(scene.png).decode("ascii")
    body = dict(model=args.model, stream=True, temperature=0,
                max_tokens=tokens,
                chat_template_kwargs={"enable_thinking": False},
                messages=[{"role": "user", "content": [
                    {"type": "image_url", "image_url": {"url": url}},
                    {"type": "text", "text": prompt + " Output only the answer."},
                ]}])
    if args.hyperflare:
        body.update(top_k=1, reasoning_effort="off")
        if args.regex:
            body["grammar"] = grammar
        if args.scores:
            body.update(logprobs=True, logprob_token_ids=[54, 34])
    elif args.regex:
        body["structured_outputs"] = {"regex": pattern}
    return body


def presence_scores(entries):
    logs = {e.get("token"): e.get("logprob") for e in entries}
    w, c = logs.get("W"), logs.get("C")
    if not all(isinstance(v, (float, int)) and v <= 0 for v in (w, c)) or max(w, c) == -math.inf:
        raise ValueError("--scores requires first-token W and C logprobs")
    peak = max(w, c)
    wait, click = math.exp(w - peak), math.exp(c - peak)
    return dict(p_wait_wc=wait / (wait + click), mass_wc=math.exp(w) + math.exp(c))


def stream_content(lines, scores=None):
    """Read OpenAI SSE, ignoring role, reasoning and usage events."""
    data = []
    for line in lines:
        line = line.rstrip(b"\r\n")
        if line.startswith(b"data:"):
            data.append(line[5:].lstrip())
        if line or not data:
            continue
        event = b"\n".join(data)
        data.clear()
        if event == b"[DONE]":
            return
        chunk = json.loads(event)
        if "error" in chunk:
            raise ValueError("SSE error: " + str(chunk["error"]))
        for choice in chunk.get("choices", []):
            if scores is not None and not scores:
                tokens = (choice.get("logprobs") or {}).get("content")
                if tokens:
                    scores.update(presence_scores(tokens[0].get("top_logprobs") or []))
            content = choice.get("delta", {}).get("content")
            if content:
                yield content
            if choice.get("finish_reason"):
                return
    raise ValueError("incomplete SSE stream")


def generate(args, scene, scores=None):
    if args.mock:
        time.sleep(args.mock_ms / 1000)
        if scene.box is None:
            yield "W"
        elif args.mode == "presence":
            yield "C"
        else:
            left, top, right, bottom = scene.box
            short = args.compact or args.percent
            limit = 99 if short else 1000
            x, y = (round(limit * v / (2 * max(1, d - 1)))
                    for v, d in zip((left + right, top + bottom), scene.size or args.size))
            separator = " " if args.percent else ""
            yield f"{x:02}{separator}{y:02}" if short else f"C {x} {y}"
        return
    headers = {"Content-Type": "application/json", "Accept": "text/event-stream"}
    request = Request(args.base_url.rstrip("/") + "/chat/completions",
                      json.dumps(payload(args, scene)).encode(), headers)
    if os.getenv("QWENDIVE_API_KEY"):
        request.add_unredirected_header("Authorization", "Bearer " + os.environ["QWENDIVE_API_KEY"])
    with urlopen(request, timeout=60) as response:
        yield from stream_content(response, scores)


def measure(args, scene, available):
    start = time.perf_counter()
    first = error = None
    reply = ""
    scores = {}
    try:
        for part in generate(args, scene, scores if args.scores else None):
            reply += part
            if first is None and part.strip():
                first = time.perf_counter()
        if args.scores and not scores:
            raise ValueError("--scores requires first-token W and C logprobs")
    except (OSError, HTTPException, ValueError, AttributeError, TypeError) as exc:
        error = str(exc)
    end = time.perf_counter()
    result = "error" if error is not None else score(
        reply, scene.box, scene.size or args.size, args.mode == "presence", args.compact, args.percent)

    def elapsed(stamp):
        return round((stamp - available) * 1000, 3) if stamp is not None else None

    return dict(scores, reply=reply, result=result, error=error, queue_ms=elapsed(start),
                first_ms=elapsed(first), total_ms=elapsed(end),
                action_ms=None if result in ("invalid", "error") else elapsed(end)), end


def run(args, scenes):
    # All arrival times are known, so a single worker can skip superseded frames
    # without a producer thread or a growing queue.
    period = args.interval_ms / 1000 if args.mode == "burst" else 0
    epoch = time.perf_counter()
    i = 0
    while i < len(scenes):
        now = time.perf_counter()
        if period and now < epoch + i * period:
            time.sleep(epoch + i * period - now)
            continue
        scene = scenes[i]
        row = dict(mode=args.mode, mock=args.mock, model=args.model, size=scene.size or args.size,
                   regex=args.regex, hyperflare=args.hyperflare, scores=args.scores,
                   dense=args.dense, strict_prompt=args.strict_prompt, interval_ms=period * 1000, index=i,
                   compact=args.compact, percent=args.percent, box=scene.box)
        if scene.image is None:
            row["seed"] = args.seed + i
        else:
            row.update(image=scene.image, label=scene.label)
        next_at = epoch + (i + 1) * period
        has_next = bool(period and i + 1 < len(scenes))
        if has_next and now >= next_at:
            row.update(result="dropped")
        else:
            timing, end = measure(args, scene, epoch + i * period if period else now)
            row.update(timing, stale=has_next and end >= next_at)
        yield row
        i += 1


def summarize(rows):
    sent = [r for r in rows if r["result"] != "dropped"]
    fresh = [r for r in sent if not r["stale"]]
    fresh_hits = [r for r in fresh if r["result"] == "hit"]
    idle = [r for r in sent if r["box"] is None]

    def count(group, *results):
        return sum(r["result"] in results for r in group)

    def latency(field, group):
        values = sorted(r[field] for r in group if r[field] is not None)
        return {f"p{p}": values[math.ceil(len(values) * p / 100) - 1] if values else None
                for p in (50, 95)}

    return dict(scenes=len(rows), sent=len(sent), dropped=len(rows) - len(sent),
                stale=len(sent) - len(fresh), invalid=count(sent, "invalid"),
                errors=count(sent, "error"), misses=count(sent, "miss"),
                accuracy=count(sent, "hit", "idle") / len(sent),
                fresh_correct=count(fresh, "hit", "idle"),
                targets=len(sent) - len(idle), hits=count(sent, "hit"),
                fresh_hits=len(fresh_hits), fresh_hit_action_ms=latency("action_ms", fresh_hits),
                idle=len(idle), false_positives=count(idle, "false_positive"),
                first_ms=latency("first_ms", sent), action_ms=latency("action_ms", sent),
                fresh_action_ms=latency("action_ms", fresh))


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["click", "presence", "burst"])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--mock", action="store_true", help="offline simulated oracle")
    source.add_argument("--base-url", help="OpenAI-compatible HTTP(S) URL ending in /v1")
    parser.add_argument("--model")
    parser.add_argument("--size", default="640x360")
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument("--percent", action="store_true", help="use W or two spaced percentages for click/burst")
    formats.add_argument("--compact", action="store_true", help="use W or four-digit XXYY for click/burst")
    parser.add_argument("--manifest", type=Path, metavar="FILE", help="evaluate all labeled images in JSON")
    parser.add_argument("--dense", action="store_true", help="use a 4x4 grid of smaller buttons")
    parser.add_argument("--strict-prompt", action="store_true", help="require an exact clickable button label")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--trials", type=int, default=20)
    parser.add_argument("--warmup", type=int, default=2)
    parser.add_argument("--interval-ms", type=int, default=50)
    parser.add_argument("--mock-ms", type=int, default=120)
    parser.add_argument("--regex", action="store_true", help="constrain the reply format")
    parser.add_argument("--hyperflare", action="store_true", help="use HyperFlare decoding options")
    parser.add_argument("--scores", action="store_true", help="record HyperFlare W/C probabilities")
    parser.add_argument("--output", default="results.jsonl")
    args = parser.parse_args(argv)
    if (args.compact or args.percent) and args.mode == "presence":
        parser.error("--compact and --percent require click or burst")
    if args.manifest and (args.mode == "burst" or args.dense):
        parser.error("--manifest requires click or presence without --dense")
    if args.scores and (not args.hyperflare or args.mode != "presence" or args.mock):
        parser.error("--scores requires presence with --hyperflare and --base-url")
    if not args.mock:
        url = urlsplit(args.base_url)
        if (url.scheme not in ("http", "https") or not url.hostname or url.query
                or url.fragment or not url.path.rstrip("/").endswith("/v1") or not args.model):
            parser.error("supply --base-url http(s)://HOST/.../v1 and --model NAME")
    if not re.fullmatch(r"[0-9]+x[0-9]+", args.size):
        parser.error("--size must be WIDTHxHEIGHT")
    args.size = tuple(map(int, args.size.split("x")))
    if args.dense and (args.size[0] < 640 or args.size[1] < 360):
        parser.error("--dense requires at least 640x360")
    if min(args.size) < 1:
        parser.error("--size dimensions must be positive")
    if not args.manifest and (args.size[0] < 240 or args.size[1] < 120):
        parser.error("minimum size is 240x120")
    if min(args.trials, args.interval_ms) < 1 or min(args.mock_ms, args.warmup) < 0:
        parser.error("trials and interval must be positive, delays and warmup nonnegative")
    return args


def main():
    args = parse_args()
    if args.mock:
        print("OFFLINE MOCK — simulated answers and timing")
    try:
        scenes = load_manifest(args.manifest, args.size) if args.manifest else None
    except (ValueError, OSError, Image.DecompressionBombError) as exc:
        raise SystemExit(f"Invalid manifest: {exc}") from exc
    for i in range(args.warmup):
        size = (max(240, args.size[0]), max(120, args.size[1])) if scenes else args.size
        scene = render(size, args.seed - i - 1, args.dense)
        row, _ = measure(args, scene, time.perf_counter())
        if row["error"]:
            raise SystemExit("Warmup failed: " + row["error"])
    if scenes is None:
        scenes = [render(args.size, args.seed + i, args.dense) for i in range(args.trials)]
    with open(args.output, "w", encoding="utf-8") as output:
        rows = list(run(args, scenes))
        for row in rows:
            print(json.dumps(row), file=output)
    print(json.dumps(dict(mode=args.mode, mock=args.mock, hyperflare=args.hyperflare,
                          scores=args.scores, **summarize(rows)), indent=2))
    if all(row["result"] in ("error", "dropped") for row in rows):
        raise SystemExit("All requests failed. See " + args.output)


if __name__ == "__main__":
    main()
