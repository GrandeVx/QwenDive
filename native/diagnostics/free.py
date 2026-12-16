"""Run a diagnostic build of the actual worker. No Mac executor or wall-clock preemption."""
import json
import subprocess
import tempfile
from pathlib import Path

from realtime.link import NativeLink


def run(link, name):
    link.start("actions")
    link.video(Path(f"/work/media/{name}.png").read_bytes())
    pcm = Path(f"/work/media/{name}.pcm").read_bytes()
    rows = []
    for i in range(0, len(pcm), 3200):
        link.submit(pcm[i:i+3200])
        r = link.result()
        if r["unit_closed"]:
            assert r["autonomous"] and not r["forced_listen"] and not r["revoked"]
            rows.append(dict(step=r["seq"]//5, emitted_listen=r["listen"], text=r["text"], end=r["end"],
                             tokens=r["output_tokens"], phase=r["phase"]))
    return rows


def main():
    with tempfile.TemporaryFile(mode="w+") as trace:
        with subprocess.Popen(["/out/trace"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=trace) as proc:
            try:
                link = NativeLink(proc)
                results = {name:run(link, name) for name in ("search", "channel")}
            finally:
                proc.stdin.close()
        trace.seek(0)
        if proc.returncode:
            raise RuntimeError(trace.read())
        for name, rows in results.items():
            with Path(f"/out/{name}-free.jsonl").open("w") as out:
                for row in rows:
                    seq, listen, speak, top = trace.readline().split()
                    assert int(seq) == row["step"]*5
                    row.update(listen=float(listen), speak=float(speak), top=int(top))
                    print(json.dumps(row), file=out)
                    if row["text"]:
                        print(name, row["step"], repr(row["text"]), flush=True)
        assert not trace.read()


if __name__ == "__main__":
    main()
