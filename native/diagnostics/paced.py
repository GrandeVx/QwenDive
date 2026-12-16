"""Feed the two installed workers the same synthetic PCM on a 20 ms clock."""
import json
import os
import sys
import time
from pathlib import Path

from realtime.link import connect
from native.diagnostics.revision import percentiles


def replay(link, directory, name, revised):
    link.start("actions")
    link.video((directory/"media"/f"{name}.png").read_bytes())
    pcm = (directory/"media"/f"{name}.pcm").read_bytes()
    rows = []
    lag = []

    def drain():
        r = link.result()
        r["arrival_ms"] = round((time.monotonic()-start)*1000, 3)
        expected = 1+(r["seq"]-1)%5 if revised else 1
        if (r["audio_tokens"] != 1 or r["unit_closed"] != (r["seq"]%5 == 0)
                or r.get("audio_window_blocks", 1) != expected):
            raise ValueError("Unexpected update cadence or speech graph")
        rows.append(r)

    start = time.monotonic()
    for i in range(len(pcm)//640):
        while link.pending and link.available():
            drain()
        target = start+(i+1)*.02
        time.sleep(max(0, target-time.monotonic()))
        lag.append((time.monotonic()-target)*1000)
        link.sample(pcm[i*640:(i+1)*640])
    while link.pending:
        drain()
    if not rows or len(rows)*3200 != len(pcm):
        raise ValueError("Missing or partial PCM blocks")
    label = "paced" if revised else "baseline"
    (directory/f"{name}-{label}.json").write_text(json.dumps(rows))
    return dict(blocks=len(rows), max_lag_ms=round(max(lag), 3),
                close_ms=percentiles(r["arrival_ms"]-100*r["seq"] for r in rows if r["unit_closed"]),
                revoked=sum(r["revoked"] for r in rows),
                output={r["seq"]//5: r["text"] for r in rows if r["text"]})


if __name__ == "__main__":
    os.environ["QWENDIVE_NATIVE"] = "1"
    for revised in (True, False):
        os.environ["QWENDIVE_REVISE"] = "1" if revised else "0"
        with connect() as engine:
            for scene in ("search", "channel"):
                print(revised, scene, replay(engine, Path(sys.argv[1]), scene, revised), flush=True)
