"""One private socket, one model, one active session. No media or prompts in logs."""
import base64
import json
import os
import secrets
import socket
import threading
import time
from array import array
from contextlib import ExitStack

VERSION = 1
LIMIT = 6 * 1024 * 1024


def send(conn, **event):
    conn.sendall(json.dumps(event, ensure_ascii=False).encode() + b"\n")


class Pacing:
    """Hold only repeated idle packets. Always advance vision changes and open turns."""
    def __init__(self, info, adaptive):
        self.adaptive = adaptive
        self.period = info["block_ms"]
        self.size = info["rate"] * self.period * 2 // 1000
        self.quiet_ms = 0
        self.generating = False

    def hold(self, audio, changed):
        data = base64.b64decode(audio, validate=True)
        if len(data) != self.size:
            raise ValueError("invalid PCM length")
        if not self.adaptive:
            return False
        # Both endpoints use little-endian PCM. Retain even brief sharp onsets.
        samples = array("h", data)
        quiet = (max(map(abs, samples)) < 700 and
                 sum(x*x for x in samples) < 80*80*len(samples))
        self.quiet_ms = self.quiet_ms + self.period if quiet else 0
        return not changed and not self.generating and self.quiet_ms > 2000


def session(engine, conn):
    sid = secrets.token_hex(8)
    send(conn, event="hello", version=VERSION, session=sid, **engine.info)
    seq = 0
    frame = staged = None
    pacing = None
    lane = None

    def emit(**reply):
        send(conn, event="result", session=sid, held=False, **reply)

    def abort(exc):
        import traceback
        traceback.print_tb(exc.__traceback__)
        print("Stream error", type(exc).__name__, flush=True)
        try:
            conn.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    with conn.makefile("rb") as stream, ExitStack() as tasks:
        while True:
            line = stream.readline(LIMIT + 1)
            if not line:
                return
            if len(line) > LIMIT or not line.endswith(b"\n"):
                raise ValueError("invalid packet")
            msg = json.loads(line)
            if msg["session"] != sid:
                raise ValueError("wrong session")
            op = msg["op"]
            if op == "close":
                return
            if op in ("start", "reset"):
                tasks.close()
                lane = None
                profile = msg.get("profile", "default")
                engine.reset(profile)
                period = engine.info.get("profile_ms", {}).get(profile, engine.info["block_ms"])
                pacing = Pacing(dict(engine.info, block_ms=period), msg.get("adaptive", True))
                seq, frame, staged = 0, None, None
                preempt = profile in ("preempt", "flow", "flow-graphs", "live", "studio")
                progressive = preempt or profile in ("progressive", "progressive-early")
                if progressive or profile in ("split", "split-prefix"):
                    from pipeline import Lane
                    lane = Lane(engine.stream(), emit, abort, progressive=progressive,
                                preempt=preempt, visual=profile in ("flow", "flow-graphs", "live", "studio"))
                    tasks.callback(lane.close)
                send(conn, event="ready", session=sid, block_ms=period)
                continue
            if lane is not None:
                lane.submit(msg)
                continue
            if msg["seq"] != seq+1 or pacing is None or not engine.active:
                raise ValueError("out of order")
            if op == "stage" and engine.info.get("stage_image") and staged is None:
                staged = msg["image"]
                if not staged:
                    raise ValueError("missing preview")
                engine.stage(staged)
                send(conn, event="staged", session=sid, seq=seq+1)
                continue
            if op != "unit":
                raise ValueError("invalid operation")
            image = msg.get("image")
            if msg.get("staged"):
                if not staged or image is not None:
                    raise ValueError("missing or ambiguous preview")
                image = staged
            staged = None
            changed = image is not None and image != frame
            if changed:
                frame = image
            if not frame:
                raise ValueError("missing frame")
            seq += 1
            held = pacing.hold(msg["audio"], changed)
            if held:
                reply = dict(text="", listen=True, end=False, audio_tokens=0, image_tokens=0,
                             prefill_ms=0, decode_ms=0)
            else:
                reply = engine.step(msg["audio"], frame)
                pacing.generating = not reply["listen"] and not reply["end"]
            send(conn, event="result", session=sid, seq=seq, held=held, **reply)


def serve(engine, path, idle=900):
    lock = threading.Lock()
    finished = time.monotonic()

    def handle(conn):
        nonlocal finished
        with conn:
            try:
                conn.settimeout(90)
                session(engine, conn)
            except (OSError, EOFError):
                pass
            except Exception as exc:
                print("Session error", type(exc).__name__, flush=True)
                try:
                    send(conn, event="error", reason=type(exc).__name__)
                except OSError:
                    pass
            finally:
                # A failed reset must never expose state to the next client.
                try:
                    engine.clear()
                except Exception:
                    os._exit(1)
                finished = time.monotonic()
                lock.release()

    os.umask(0o077)
    if os.path.exists(path):
        os.unlink(path)
    with socket.socket(socket.AF_UNIX) as sock:
        sock.bind(path)
        sock.listen(4)
        sock.settimeout(3)
        print("Ready", engine.info, flush=True)
        while lock.locked() or time.monotonic()-finished < idle:
            try:
                conn, _ = sock.accept()
            except socket.timeout:
                continue
            if lock.acquire(False):
                threading.Thread(target=handle, args=(conn,), daemon=True).start()
            else:
                with conn:
                    try:
                        send(conn, event="busy")
                    except OSError:
                        pass


if __name__ == "__main__":
    from venus import Venus
    serve(Venus(), "/run/qwendive/engine.sock")
