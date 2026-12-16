"""Five independent English requests to the real Studio model, with synthetic audio."""
import contextlib
import io
import json
import secrets
import tempfile
from pathlib import Path

from lab.realtime_check import utterance
from lab.stream_check import replay
from lab.web_check import webkit
from studio import PAGE, WIDTH, HEIGHT, execute

CASES = [
    "How many subscribers are there? Just say the number.",
    "Please point to the New task field.",
    "Write Call Alex in the New task field.",
    "Click the first task on the checklist.",
    "Pin a note saying Call Maya.",
]


def probe():
    for question in CASES:
        with webkit(f"{PAGE}?seed=0&run={secrets.token_hex(8)}", WIDTH, HEIGHT) as view:
            trial(view, question)


def trial(view, question):
    with tempfile.TemporaryDirectory() as tmp:
        pcm = utterance(question, Path(tmp)/"prompt.wav", 6)
    image = view.png()
    with contextlib.redirect_stdout(io.StringIO()):
        rows = replay("studio", pcm, [image]*(len(pcm)//6400))
    action = next((r.get("action") or "POINT|%d|%d" % tuple(r["point"])
                   for r in rows if "action" in r or "point" in r), None)
    message = None
    if action and image == view.png():
        message = execute(view, action)
    caption = next((r["caption"] for r in reversed(rows) if "caption" in r), None)
    outcome = dict(question=question, caption=caption, action=action, execution=message,
                   ends=sum(r["end"] for r in rows), phase=rows[-1]["phase"])
    print(json.dumps(outcome), flush=True)


if __name__ == "__main__":
    probe()
