"""Desktop session controller. Only the Swift panel can activate capture."""
import base64
import hashlib
import json
import queue
import subprocess
import threading
import time
from array import array
from collections import deque
from pathlib import Path

from realtime.duplex import Activity
from realtime.link import OBSERVATION, PROGRESSIVE, connect


def point(value):
    parts = value.strip().split("|")
    if len(parts) != 3 or parts[0].upper() not in ("POINT", ""):
        return None
    coords = [s.strip() for s in parts[1:]]
    if all(1 <= len(s) <= 4 and s.isascii() and s.isdecimal() and int(s) <= 1000 for s in coords):
        return [int(s) for s in coords]


def studio_action(value):
    """Parse only complete output from the isolated workspace profile."""
    if len(value) > 125 or not value.isprintable():
        return None
    kind, _, args = value.partition("|")
    if value == "ERASE":
        return value
    if kind == "NOTE" and args.strip() and len(args) <= 120:
        return value
    if kind in ("CLICK", "POINT", "WRITE"):
        parts = args.split("|", 2)
        if len(parts) != (3 if kind == "WRITE" else 2):
            return None
        if kind == "WRITE" and (not parts[2].strip() or len(parts[2]) > 96):
            return None
        xy = point("|" + "|".join(parts[:2]))
        if xy is not None:
            return "|".join([kind, str(xy[0]), str(xy[1]), *parts[2:]])


class Turns:
    """Surface partial captions immediately, apply only complete display commands."""
    def __init__(self, live=False, studio=False):
        self.studio = studio
        self.live = live
        self.frame = None
        self.text = ""

    def preview(self, fragment):
        """Show provisional prose without mutating state or interpreting coordinates."""
        value = (self.text + fragment).strip()
        head = value.upper()
        if not value or head.startswith(("POINT|", "|", "<")) or "POINT|".startswith(head):
            return None
        return value[-180:]

    def update(self, reply):
        if self.live and reply["text"] and not self.text:
            self.frame = reply.get("committed_frame")
        self.text = (self.text + reply["text"])[-2048:]
        result = {}
        if self.live and reply.get("phase") in ("silent", "stalled"):
            self.text = ""
            return result
        value = self.text.strip()
        if self.studio and value.partition("|")[0].upper() in ("CLICK","WRITE","NOTE","ERASE","POINT"):
            if not reply["end"]:
                return {}
            self.text = ""
            kind, sep, body = value.partition("|")
            command = studio_action(kind.upper() + sep + body)
            if command and self.frame and self.frame == reply.get("committed_frame"):
                return dict(action=command)
            return dict(point_missing=True)
        if self.live:
            # The pinned decoder sometimes omits the leading marker entirely.
            # Accept only a whole, terminated pair. Never extract numbers from prose.
            value = value.partition("<think>")[0].strip()
            marker = value.upper()
            if marker.startswith(("POINT|", "|")) or (not reply["end"] and "POINT|".startswith(marker)):
                if reply["end"]:
                    xy = point(value)
                    self.text = ""
                    if xy is not None and self.frame and self.frame == reply.get("committed_frame"):
                        return dict(point=xy)
                    return dict(point_missing=True)
                return result
        if reply["text"].strip() and value:
            result["caption"] = value
        if reply["end"]:
            self.text = ""
            if value.startswith("NOTE|") and value[5:].strip():
                result["note"] = value[5:].strip()[:300]
            elif value == "ERASE":
                result["erase"] = True
        return result


class DialogueFeedback:
    """Track visible responses in media time, independently of decoder LISTENs."""
    def __init__(self):
        self.last_voice = None
        self.status = "waiting"

    def update(self, reply, visible):
        seq = reply["seq"]  # one synchronized acknowledgment per 100 ms
        if self.last_voice is None or reply["voice"]:
            self.last_voice = seq
        if visible:
            self.status = "idle" if reply["end"] else "answer"
        elif reply["phase"] == "stalled" or (self.status == "answer" and reply.get("revoked")):
            self.status = "stalled"
        elif self.status == "answer" and reply["end"]:
            self.status = "idle"
        elif self.status == "waiting" and seq - self.last_voice >= 30:
            self.status = "silent"
        return "voice" if reply["voice"] else self.status


class Session:
    def __init__(self, number, send, profile="default"):
        self.number = number
        # Both synchronized launchers use the same media protocol. The
        # conversation worker has a separate prompt and a captions-only client.
        self.dialogue_ms = {"dialogue": 500, "dialogue-1s": 1000}.get(profile, 0)
        if self.dialogue_ms:
            profile = "actions"
        self.observer = profile in OBSERVATION or profile == "live"
        self.retain = profile in OBSERVATION or profile == "actions"
        self.progressive = profile in PROGRESSIVE
        self.split = self.progressive or profile in ("split", "split-prefix")
        self.last_video = None
        self.inflight = 0
        self.shown = 0
        self.activity = Activity() if self.split or profile == "duplex" else None
        self.onset = threading.Event()
        self.stage_video = profile in ("stage", "fp8-stage")
        self.profile = {"raw": "default", "stage": "default", "fp8-stage": "fp8"}.get(profile, profile)
        self.adaptive = profile != "raw"
        self.epoch = 0
        self.send = send
        self.done = threading.Event()
        self.frame_ready = threading.Event()
        self.frame = None
        self.process = None
        self.fault = None
        self.units = queue.Queue(maxsize=125 if self.progressive else 5)
        self.parts = bytearray()
        self.level = 0
        self.high = 0

    def emit(self, **event):
        if not self.done.is_set():
            self.send(id=self.number, epoch=self.epoch, **event)

    def opened(self, process):
        self.process = process
        if self.done.is_set():
            process.terminate()

    def stop(self):
        self.done.set()
        self.frame_ready.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()

    def audio(self, piece, size):
        if not self.parts:
            self.block_epoch = self.epoch
        # Coalesce optional previews while a reply is outstanding. The final
        # image at each audio boundary is always sent, including under load.
        if (self.split and not self.inflight and self.block_epoch == self.epoch and self.frame
                and self.frame is not self.last_video and self.units.empty() and len(self.parts)+len(piece) < size):
            self.last_video = self.frame
            self.units.put_nowait((self.block_epoch, time.monotonic(), None, self.last_video, 0, 0))
        if self.activity and self.block_epoch == self.epoch and self.activity.feed(piece):
            self.onset.set()
        self.parts.extend(piece)
        if len(self.parts) < size:
            # One optional preview, 300 ms before the audio block ends.
            if (self.stage_video and self.block_epoch == self.epoch and self.frame
                    and len(self.parts)*10 == size*7 and self.units.empty()):
                self.units.put_nowait((self.epoch, time.monotonic(), None, self.frame, 0, 0))
            return
        if len(self.parts) != size:
            raise ValueError("Dimensione audio errata")
        if self.block_epoch == self.epoch:
            revision = self.activity.revision if self.activity else 0
            self.units.put_nowait((self.block_epoch, time.monotonic(), bytes(self.parts),
                                   self.frame, self.high, revision))
        self.high = 0
        self.parts.clear()

    def capture(self, link):
        import sounddevice as sd
        size = 640 if self.progressive else 2*link.rate*link.block_ms//1000

        def callback(data, frames, timing, status):
            if self.done.is_set():
                raise sd.CallbackAbort
            if status:
                self.fault = "Audio interrotto · riavvia la sessione"
                raise sd.CallbackAbort
            self.level = max(map(abs, array("h", bytes(data))), default=0)
            self.high = max(self.high, self.level)
            try:
                self.audio(data, size)
            except (queue.Full, ValueError):
                self.fault = "Coda audio piena · riavvia la sessione"
                raise sd.CallbackAbort

        with sd.RawInputStream(samplerate=link.rate, blocksize=link.rate//(50 if self.activity else 10),
                               channels=1, dtype="int16", callback=callback):
            self.emit(state="live", block_ms=link.block_ms)
            sender = threading.Thread(target=self.consume, args=(link,), daemon=True)
            sender.start()
            while not self.done.is_set():
                if self.onset.wait(.2):
                    self.onset.clear()
                    self.emit(onset=self.activity.revision)
                if self.fault:
                    raise RuntimeError(self.fault)
                self.emit(peak=self.level, pending=self.units.qsize()+self.inflight)

    def responses(self, link):
        """One transport owner. Keep reading results while new media is in flight."""
        pending = deque()
        epoch = stage_ms = 0
        sent_image = None
        while not self.done.is_set():
            if pending and (link.available() or len(pending) == (25 if self.progressive else 5) or epoch != self.epoch
                            or time.monotonic()-pending[0][2] > 15):
                reply = link.read_update() if self.profile == "responsive" else link.result()
                if reply.get("partial"):
                    yield (*pending[0], reply)
                    continue
                self.inflight -= 1
                yield (*pending.popleft(), reply)
                continue
            try:
                unit_epoch, captured, audio, image, high, revision = self.units.get(
                    timeout=.01 if pending else .25)
            except queue.Empty:
                continue
            if self.done.is_set() or unit_epoch != self.epoch:
                continue
            if epoch != unit_epoch:
                while pending:
                    link.result()
                    pending.popleft()
                    self.inflight -= 1
                link.start(self.profile, adaptive=self.adaptive)
                epoch = unit_epoch
                stage_ms = 0
                sent_image = None
            if self.done.is_set() or epoch != self.epoch:
                continue
            begin = time.monotonic()
            if self.split:
                if audio is None and not self.units.empty():
                    continue
                # Observation modes preserve every sampled change, even during decoding.
                if not self.progressive or (image is not sent_image and
                        (self.retain or len(pending) < 2 or link.index % 25 == 24)):
                    link.video(image)
                    sent_image = image
                if audio is not None:
                    if self.progressive:
                        if not link.sample(audio):
                            continue
                    else:
                        link.submit(audio)
                    pending.append((epoch, captured, begin, high, revision, 0))
                    self.inflight += 1
            elif audio is None:
                if begin-captured < .075 and self.units.empty() and link.stage(image):
                    stage_ms = round((time.monotonic()-begin)*1000)
            else:
                yield epoch, captured, begin, high, revision, stage_ms, link.push(audio, image)
                stage_ms = 0

    def consume(self, link):
        studio = self.profile in ("studio", "actions")
        live = self.observer or studio
        turns = Turns(live, studio)
        feedback = DialogueFeedback()
        previous_epoch = previous_revision = 0
        try:
            for epoch, captured, begin, high, revision, stage_ms, reply in self.responses(link):
                now = time.monotonic()
                if self.done.is_set() or epoch != self.epoch:
                    continue
                stale = self.activity is not None and revision != self.activity.revision
                if previous_epoch != epoch or previous_revision != revision:
                    feedback = DialogueFeedback()
                if (stale or reply.get("interrupted") or previous_epoch != epoch
                        or (live and previous_revision != revision)):
                    turns = Turns(live, studio)
                previous_epoch, previous_revision = epoch, revision
                if reply.get("partial"):
                    if not stale and self.profile == "responsive" and not self.activity.active:
                        value = turns.preview(reply["text"])
                        if value:
                            self.send(id=self.number, epoch=epoch, revision=revision, preview=value)
                    continue
                stats = dict(peak_audio=high, seq=reply["seq"], listen=reply["listen"],
                             audio=reply["audio_tokens"], vision=reply["image_tokens"],
                             delay=round((now-captured)*1000), queue=round((begin-captured)*1000),
                             prefill=round(reply["prefill_ms"]), decode=round(reply["decode_ms"]))
                if self.activity:
                    stats.update(block_ms=link.block_ms, revision=revision, stale=stale)
                stats["stage_ms"] = stage_ms
                for key in ("phase", "release", "loop", "duplicate", "recovered", "observed_frames", "autonomous", "retry", "superseded", "committed_frame", "graph_hits", "image_hits", "revoked", "stop_ms", "settled_ms",
                            "sync_media", "ahead_ms", "sync_wait_ms", "discard", "discarded_tokens",
                            "deferred", "unit_closed", "refreshed", "prepared", "frame", "videos", "dropped", "vision_ms", "ready_ms", "audio_ms", "audio_window_blocks",
                            "voice", "interrupted", "forced_listen", "staged", "precision", "vision_hit", "context_tokens", "evicted_tokens", "forwards", "output_tokens",
                            "attention", "graph_replays", "capture_ms"):
                    if key in reply:
                        stats[key] = reply[key]
                stats["held"] = reply["held"]
                stats["text_chars"] = len(reply["text"])
                stats["end"] = reply["end"]
                sync = reply.get("sync_media")
                suppressed = stale or reply.get("revoked") or (sync and not revision)
                update = {} if suppressed else turns.update(reply)
                if self.dialogue_ms:
                    update = {k: v for k, v in update.items() if k == "caption"}
                if ("point" in update or "action" in update) and (reply["committed_frame"] != link.frame
                                          or not self.frame or hashlib.sha256(self.frame).digest() != link.previous):
                    update = dict(point_missing=True)
                if self.profile == "studio" and ("point" in update or "action" in update):
                    update["decision_hash"] = link.previous
                if self.profile == "actions" and "action" in update:
                    command = update.pop("action")
                    kind, *args = command.split("|", 3)
                    if kind == "POINT":
                        update["point"] = list(map(int, args))
                    elif kind in ("CLICK", "WRITE"):
                        update["proposal"] = command
                        update["image_id"] = link.previous.hex()
                if self.profile not in ("notes", "fp8-notes"):
                    update.pop("note", None)
                    update.pop("erase", None)
                if self.observer:
                    stats.update(point_sent="point" in update, point_rejected="point_missing" in update,
                                 overlays_shown=self.shown)
                if sync and not stale:
                    stats["dialogue"] = bool(self.dialogue_ms)
                    stats["decision_ms"] = self.dialogue_ms or 500
                    stats["feedback"] = feedback.update(reply, bool(update)) if revision else "idle"
                print(json.dumps(stats), flush=True)
                self.send(id=self.number, epoch=epoch, **stats, **update)
        except Exception as error:
            self.fault = str(error) or "Connessione interrotta"

    def run(self):
        try:
            with connect(self.opened, dialogue_ms=self.dialogue_ms) as link:
                if self.done.is_set():
                    return
                link.start(self.profile, adaptive=self.adaptive)
                if link.rate % 50 or link.block_ms % 100:
                    raise ValueError("Cadenza audio non supportata")
                self.emit(state="ready", model=link.info["model"], edge=link.info["max_edge"])
                if not self.frame_ready.wait(45):
                    raise TimeoutError("Nessuna immagine · verifica Registrazione schermo")
                if not self.done.is_set():
                    self.capture(link)
        except Exception as error:
            self.emit(state="error", message=str(error))
        finally:
            self.done.set()
            self.frame = None


def main():
    ui = Path(__file__).parent / "mac/desktop.swift"
    lock = threading.Lock()
    with subprocess.Popen(["swift", str(ui)], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as app:
        def send(**event):
            with lock:
                app.stdin.write(json.dumps(event).encode()+b"\n")
                app.stdin.flush()

        session = None
        try:
            for line in app.stdout:
                event = json.loads(line)
                if event["op"] == "start":
                    if session:
                        session.stop()
                    session = Session(event["id"], send, event["data"])
                    threading.Thread(target=session.run, daemon=True).start()
                elif session and session.number == event["id"]:
                    if event["op"] == "stop":
                        session.stop()
                    elif event["op"] == "overlay":
                        session.shown += 1
                    elif event["op"] == "reset":
                        session.epoch += 1
                        if session.activity:
                            session.last_video = None
                            session.activity = Activity()
                            session.onset.clear()
                    elif event["op"] == "frame" and not session.done.is_set():
                        session.frame = base64.b64decode(event["data"], validate=True)
                        session.frame_ready.set()
        finally:
            if session:
                session.stop()
            app.stdin.close()
            if app.poll() is None:
                app.terminate()
        return app.wait()


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        pass
