"""Client transport. A connection owns one independent conversation."""
import base64
import hashlib
import json
import os
import select
import struct
import subprocess
import time
from collections import deque
from contextlib import contextmanager


OBSERVATION = ("vision", "open", "fast", "responsive")
NATIVE = ("live", "studio", *OBSERVATION, "actions")
PROGRESSIVE = (*OBSERVATION, "actions", "progressive", "progressive-early", "preempt", "flow", "flow-graphs", "live", "studio")
SPLIT = ("split", "split-prefix", *PROGRESSIVE)


class Link:
    def __init__(self, process):
        self.process = process
        self.buffer = bytearray()
        self.pending = deque()
        self.split = self.progressive = False
        self.info = self.receive("hello", 450)
        self.sid = self.info["session"]
        if (self.info["version"] != 1 or self.info["audio"] != "pcm16le"
                or self.info["image"] != "png"):
            raise RuntimeError("Protocollo non compatibile")
        self.block_ms = self.info["block_ms"]
        self.rate = self.info["rate"]
        self.seq = 0
        self.previous = self.staged = None

    def receive(self, expected, timeout):
        stream = self.process.stdout
        end = time.monotonic() + timeout
        while b"\n" not in self.buffer:
            remaining = end - time.monotonic()
            if remaining <= 0 or not select.select([stream], [], [], remaining)[0]:
                raise TimeoutError("La Spark non risponde")
            chunk = os.read(stream.fileno(), 65536)
            if not chunk:
                raise ConnectionError("Connessione alla Spark chiusa")
            self.buffer.extend(chunk)
        data, _, self.buffer = self.buffer.partition(b"\n")
        reply = json.loads(data)
        if reply.get("event") == "busy":
            raise RuntimeError("Spark occupata da un’altra sessione")
        if reply.get("event") != expected or (expected != "hello" and reply.get("session") != self.sid):
            raise RuntimeError("Risposta Spark inattesa · " + str(reply.get("reason", expected)))
        return reply

    def send(self, op, **data):
        self.process.stdin.write(json.dumps(dict(session=self.sid, op=op, **data)).encode()+b"\n")
        self.process.stdin.flush()

    def start(self, profile="default", adaptive=True):
        periods = self.info.get("profile_ms", {})
        if self.pending:
            raise RuntimeError("Risposte audio ancora in corso")
        if profile in ("duplex", "duplex-200", *SPLIT) and profile not in periods:
            raise RuntimeError("Profilo duplex non disponibile sulla Spark")
        self.send("start", profile=profile, adaptive=adaptive)
        ready = self.receive("ready", 45)
        self.block_ms = ready.get("block_ms", self.info["block_ms"])
        if self.block_ms != periods.get(profile, self.info["block_ms"]):
            raise RuntimeError("Cadenza diversa da quella richiesta")
        self.previous = self.staged = None
        self.seq = self.frame = self.index = 0
        self.progressive = profile in PROGRESSIVE
        self.split = profile in SPLIT

    def media(self, op, number, payload):
        if op == "video":
            self.send(op, frame=number, image=base64.b64encode(payload).decode())
        else:
            self.send(op, frame=self.frame, index=number, audio=base64.b64encode(payload).decode())

    def video(self, image):
        if not self.split or not image:
            raise ValueError("Flusso video non disponibile")
        digest = hashlib.sha256(image).digest()
        if digest != self.previous:
            self.frame += 1
            self.media("video", self.frame, image)
            self.previous = digest
        return self.frame

    def sample(self, pcm):
        if not self.progressive or not self.frame or len(pcm) != 640:
            raise ValueError("Campione audio non valido")
        if len(self.pending) >= 25:
            raise RuntimeError("Coda inferenza piena")
        self.index += 1
        self.media("sample", self.index, pcm)
        if self.index % 5:
            return False
        self.seq += 1
        self.pending.append((self.seq, self.frame))
        return True

    def submit(self, audio):
        if not self.split or not self.frame or len(audio) != 2*self.rate*self.block_ms//1000:
            raise ValueError("Blocco audio non valido o immagine iniziale mancante")
        if self.progressive:
            if self.index % 5:
                raise ValueError("Blocco audio già iniziato")
            for offset in range(0, len(audio), 640):
                self.sample(audio[offset:offset+640])
            return
        if len(self.pending) >= 5:
            raise RuntimeError("Coda inferenza piena")
        self.seq += 1
        self.send("audio", frame=self.frame, seq=self.seq, audio=base64.b64encode(audio).decode())
        self.pending.append((self.seq, self.frame))

    def available(self):
        return b"\n" in self.buffer or bool(select.select([self.process.stdout], [], [], 0)[0])

    def result(self):
        while True:
            event = self.read_update()
            if not event.get("partial"):
                return event

    def read_update(self):
        if not self.pending:
            raise RuntimeError("Nessuna risposta attesa")
        reply = self.receive("result", 15)
        if (reply["seq"], reply["frame"]) != self.pending[0]:
            raise RuntimeError("Risposta audio o video fuori sequenza")
        if not reply.get("partial"):
            self.pending.popleft()
        return reply

    def stage(self, image):
        if self.split or not self.info.get("stage_image") or self.staged is not None:
            return False
        digest = hashlib.sha256(image).digest()
        if digest == self.previous:
            return False
        self.send("stage", seq=self.seq+1, image=base64.b64encode(image).decode())
        if self.receive("staged", 15)["seq"] != self.seq+1:
            raise RuntimeError("Anteprima fuori sequenza")
        self.staged = digest
        return True

    def push(self, audio, image):
        if len(audio) != 2*self.rate*self.block_ms//1000 or not image:
            raise ValueError("Blocco multimediale incompleto")
        if self.split:
            if self.pending:
                raise RuntimeError("Risposte audio ancora in corso")
            self.video(image)
            self.submit(audio)
            return self.result()
        digest = hashlib.sha256(image).digest()
        self.seq += 1
        staged = self.staged == digest
        self.send("unit", seq=self.seq, audio=base64.b64encode(audio).decode(), staged=staged,
                  image=None if staged or digest == self.previous else base64.b64encode(image).decode())
        self.staged = None
        reply = self.receive("result", 15)
        if reply.get("seq") != self.seq:
            raise RuntimeError("Risposta fuori sequenza")
        self.previous = digest
        reply["staged"] = staged
        return reply


class NativeLink(Link):
    """Binary media to the private GB10 process. Responses share the v1 schema."""
    def send(self, op, **data):
        if op != "start" or data["profile"] not in NATIVE:
            raise ValueError("Profilo nativo non supportato")
        self.media("start", NATIVE.index(data["profile"]), b"")

    def media(self, op, number, payload):
        code = {"start": 1, "video": 2, "sample": 3}[op]
        self.process.stdin.write(struct.pack("<III", code, number, len(payload)) + payload)
        self.process.stdin.flush()


@contextmanager
def connect(on_open=None, *, dialogue_ms=0):
    host = os.environ.get("OMNI_HOST", "qwendive-spark")
    native = os.environ.get("QWENDIVE_NATIVE") == "1"
    command = "bash qwendive-native/run.sh" if native else "python3 -u qwendive-realtime/connect.py"
    if dialogue_ms:
        if dialogue_ms not in (500, 1000) or not native or os.environ.get("QWENDIVE_SYNC") != "1":
            raise ValueError("Conversazione disponibile solo con il motore sincronizzato")
        command = ("bash qwendive-native/dialogue-1s/run.sh" if dialogue_ms == 1000
                   else "bash qwendive-native/dialogue/run.sh")
    elif native and os.environ.get("QWENDIVE_SYNC") == "1":
        command = "bash qwendive-native/sync/run.sh"
    elif native and os.environ.get("QWENDIVE_REVISE") == "1":
        command = "bash qwendive-native/revision/run.sh"
    with subprocess.Popen(["ssh", "-T", "-oBatchMode=yes", "-oConnectTimeout=8",
                           "-oServerAliveInterval=10", "-oServerAliveCountMax=2",
                           "--", host, command],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        try:
            if on_open:
                on_open(process)
            yield (NativeLink if native else Link)(process)
        finally:
            try:
                process.stdin.close()
            except BrokenPipeError:
                pass
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
