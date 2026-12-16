"""Compare full screenshots, isolated updates and shared visual prefixes on HyperFlare."""
import argparse
import base64
import io
import json
import math
import random
import time
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw, ImageFont

from lab import qwendive as q


MODES = ("full", "patch", "prefix", "anchored")
INSTRUCTIONS = {
    "full": "Current screenshot.",
    "patch": "Current screenshot crop.",
    "prefix": "Reference screenshot followed by an update. The latest image replaces the loading tile.",
}
QUESTION = ('Is there an enabled button labeled exactly "Continua" in the current view? '
            'Ignore headings, plain text, disabled buttons and similar spellings. Reply only C for yes or W for no.')


def png(image):
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def scenes(seed, trials):
    rng = random.Random(seed)
    # Use the shuffled target slot, clearing it before creating the shared reference.
    while True:
        scene = q.render((1280, 720), rng.getrandbits(64), dense=True)
        if scene.box:
            break
    base = Image.open(io.BytesIO(scene.png))
    x, y = scene.box[:2]
    origin = (x // 320 * 320, y // 144 * 144)
    tile = Image.new("RGB", (320, 144), "#eff3fa")
    draw = ImageDraw.Draw(tile)
    small = ImageFont.load_default(size=18)
    font = ImageFont.load_default(size=32)
    draw.rounded_rectangle((8, 3, 311, 140), 14, "white")
    loading = tile.copy()
    ImageDraw.Draw(loading).text((160, 72), "Caricamento...", "#64748b", font=small, anchor="mm")
    base.paste(loading, origin)
    reference = png(base)

    negatives = ["Continuo", "Continui", "Annulla", "disabled", "plain"]
    labels = ["Continua"] * (trials // 2) + [negatives[i % len(negatives)] for i in range(trials // 2)]
    rng.shuffle(labels)
    orders = rng.sample(range(100000, 1000000 + trials), trials)
    rows = []
    for label, order in zip(labels, orders):
        patch = tile.copy()
        draw = ImageDraw.Draw(patch)
        draw.text((160, 19), f"Ordine #{order}", "#475569", font=small, anchor="mm")
        cx, cy = 160 + rng.randint(-10, 10), 72 + rng.randint(-2, 2)
        color = rng.choice(["#204bbc", "#156553", "#364799"])
        if label == "disabled":
            color = "#c5cbd6"
        if label != "plain":
            draw.rounded_rectangle((cx - 96, cy - 32, cx + 95, cy + 31), rng.choice([0, 9]), color)
        text = "Continua" if label in ("disabled", "plain") else label
        draw.text((cx, cy), text, "#172b50" if label == "plain" else "white", font=font, anchor="mm")
        base.paste(patch, origin)
        rows.append((label, png(base), png(patch)))
    return reference, rows


def image_part(image):
    url = "data:image/png;base64," + base64.b64encode(image).decode("ascii")
    return dict(type="image_url", image_url=dict(url=url))


def user_message(seed, mode, images, question=QUESTION):
    content = [dict(type="text", text=f"{mode} {seed}. {INSTRUCTIONS[mode]}")]
    content.extend(map(image_part, images))
    content.append(dict(type="text", text=question))
    return dict(role="user", content=content)


def measure(args, messages):
    body = dict(model=args.model, stream=False, temperature=0, top_k=1, reasoning_effort="off",
                max_tokens=1, chat_template_kwargs=dict(enable_thinking=False), messages=messages)
    if args.grammar:
        body["grammar"] = q.PRESENCE_GRAMMAR
    request = Request(args.base_url.rstrip("/") + "/chat/completions",
                      json.dumps(body).encode(), {"Content-Type": "application/json"})
    start = time.perf_counter()
    with urlopen(request, timeout=60) as response:
        data = json.load(response)
    ms = (time.perf_counter() - start) * 1000
    usage = data.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    multimodal = details.get("multimodal_tokens") or {}
    return dict(wall_ms=ms, reply=data["choices"][0]["message"]["content"], usage=usage,
                prompt_tokens=usage.get("prompt_tokens"),
                cached_tokens=details.get("cached_tokens", usage.get("cached_tokens")),
                image_tokens=multimodal.get("image", details.get("image_tokens", usage.get("image_tokens"))))


def summarize(rows):
    def percentiles(key):
        values = sorted(r[key] for r in rows if r[key] is not None)
        return {f"p{p}": values[math.ceil(len(values) * p / 100) - 1] if values else None
                for p in (50, 95)}

    return dict(requests=len(rows), accuracy=sum(r["correct"] for r in rows) / len(rows),
                hits=sum(r["reply"] == "C" and r["correct"] for r in rows),
                false_positives=sum(r["reply"] == "C" and not r["correct"] for r in rows),
                invalid=sum(r["reply"] not in ("C", "W") for r in rows),
                first_ms=rows[0]["wall_ms"], first_cached_tokens=rows[0]["cached_tokens"],
                cache_reports=sum(r["cached_tokens"] is not None for r in rows),
                **{k: percentiles(k) for k in ("wall_ms", "cached_tokens", "prompt_tokens", "image_tokens")})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8894/v1")
    parser.add_argument("--model", default="Qwen4-35B-A3B")
    parser.add_argument("--trials", type=int, default=40)
    parser.add_argument("--seed", type=int, default=random.getrandbits(32))
    parser.add_argument("--grammar", action="store_true")
    parser.add_argument("--output", default="prefix_probe.jsonl")
    args = parser.parse_args(argv)
    if args.trials < 2 or args.trials % 2:
        parser.error("--trials must be positive and even")
    reference, samples = scenes(args.seed, args.trials)
    with open(args.output, "w") as output:
        for mode in MODES:
            summary = dict(seed=args.seed, mode=mode, grammar=args.grammar)
            if mode == "anchored":
                first = user_message(args.seed, "prefix", [reference],
                                     "Reply W to acknowledge the reference screenshot.")
                setup = measure(args, [first])
                reply = setup["reply"]
                if not isinstance(reply, str) or not reply.strip():
                    raise ValueError("Empty reference acknowledgement")
                history = [first, dict(role="assistant", content=reply)]
                summary["setup"] = setup
            rows = []
            for i, (label, full, patch) in enumerate(samples):
                if mode == "anchored":
                    content = [image_part(patch), dict(type="text", text=QUESTION)]
                    messages = history + [dict(role="user", content=content)]
                else:
                    images = {"full": [full], "patch": [patch], "prefix": [reference, patch]}
                    messages = [user_message(args.seed, mode, images[mode])]
                expected = "C" if label == "Continua" else "W"
                result = measure(args, messages)
                row = dict(seed=args.seed, model=args.model, mode=mode, grammar=args.grammar, trial=i, variant=label,
                           expected=expected, correct=result["reply"] == expected, **result)
                print(json.dumps(row), file=output, flush=True)
                rows.append(row)
            print(json.dumps(dict(**summary, **summarize(rows))), flush=True)


if __name__ == "__main__":
    main()
