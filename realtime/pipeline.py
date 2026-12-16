"""One FIFO per encoder, one writer for the shared causal history."""
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from threading import Condition, Thread
from time import monotonic


class Lane:
    """Drop a superseded video only until an audio boundary pins it."""
    def __init__(self, backend, emit, abort, progressive=False, preempt=False, visual=False):
        self.visual = visual
        self.latest = None
        self.detail_revision = 0
        self.onset = (0, None)
        self.activity = None
        if preempt:
            from duplex import Activity
            self.activity = Activity()
        self.packets = AudioPackets() if progressive else None
        self.backend, self.emit, self.abort = backend, emit, abort
        self.audio = ThreadPoolExecutor(1, thread_name_prefix="audio")
        self.video = ThreadPoolExecutor(1, thread_name_prefix="vision")
        self.events = deque()
        self.condition = Condition()
        self.closed = False
        self.pending = self.dropped = 0
        self.frame_id = self.seq = 0
        self.writer = Thread(target=self.run, name="history")
        self.writer.start()

    def submit(self, msg):
        with self.condition:
            if self.closed:
                raise RuntimeError("Pipeline closed")
            frame = msg["frame"]
            if msg["op"] == "video":
                if frame != self.frame_id + 1 or not msg["image"]:
                    raise ValueError("Invalid frame")
                self.frame_id = frame
                if getattr(self.backend, "live", False) is True:
                    self.last_image = msg["image"]
                if self.visual:
                    if self.latest:
                        self.dropped += 1
                        slot, future = self.latest
                        if not slot.get("encoded"):
                            slot.update(frame=frame, image=msg["image"])
                            return
                    slot = dict(frame=frame, image=msg["image"])
                    self.latest = slot, self.video.submit(self.encode_video, slot)
                    return
                # A replaceable slot keeps even the executor's work queue bounded.
                if self.events and self.events[-1][0] == "video":
                    slot = self.events[-1][1]
                    self.dropped += 1
                    if not slot.get("encoded"):
                        slot.update(frame=frame, image=msg["image"])
                        return
                    self.events.pop()
                slot = dict(frame=frame, image=msg["image"])
                self.events.append(("video", slot, self.video.submit(self.encode_video, slot)))
            elif msg["op"] in ("audio", "sample"):
                if self.packets is not None:
                    if not frame or frame != self.frame_id:
                        raise ValueError("Invalid sample frame")
                    msg = self.packets.accept(msg)
                    if self.activity and self.activity.feed(self.packets.last):
                        self.onset = self.activity.revision, monotonic()
                    if msg is None:
                        return
                elif msg["op"] != "audio":
                    raise ValueError("Unexpected sample")
                if not frame or frame != self.frame_id or msg["seq"] != self.seq + 1:
                    raise ValueError("Invalid audio boundary")
                if self.pending >= (25 if self.packets else 5):
                    raise ValueError("Audio queue full")
                self.seq += 1
                self.pending += 1
                item = dict(frame=frame, seq=self.seq, received=monotonic(), dropped=self.dropped)
                item["revision"] = self.onset[0]
                if self.visual and self.seq % 5 == 0:
                    item["visual"], self.latest = self.latest, None
                    if (getattr(self.backend, "live", False) is True and not self.activity.active
                            and self.activity.voiced >= 10 and self.activity.revision != self.detail_revision):
                        # Pin the exact image paired with the first post-speech decision.
                        self.detail_revision = self.activity.revision
                        item["visual"] = (dict(frame=frame), self.video.submit(
                            self.backend.video, self.last_image, 4))
                self.events.append(("audio", item, self.audio.submit(self.backend.audio, msg["audio"])))
            else:
                raise ValueError("Unknown stream operation")
            self.condition.notify()

    def encode_video(self, slot):
        while True:
            with self.condition:
                frame, image = slot["frame"], slot["image"]
            features = self.backend.video(image)
            with self.condition:
                if frame == slot["frame"] or self.closed:
                    slot["encoded"] = True
                    return features

    def run(self):
        try:
            last = 0
            videos = 0
            vision_ms = 0
            while True:
                with self.condition:
                    self.condition.wait_for(lambda: self.closed or self.events)
                    if self.closed:
                        return
                    kind, item, future = self.events.popleft()
                features = future.result()
                if kind == "video":
                    vision_ms += self.backend.observe(features)
                    last = item["frame"]
                    videos += 1
                    continue
                if item.get("visual"):
                    slot, vision = item["visual"]
                    vision_ms += self.backend.observe(vision.result())
                    last = slot["frame"]
                    videos += 1
                dirty = item["frame"] != last
                if dirty and (not self.visual or item["seq"] % 5 == 0):
                    raise RuntimeError("Mismatched visual history")
                wait = (monotonic() - item["received"]) * 1000
                if self.packets:
                    # Do not let a provisional KV write delay the next audio
                    # boundary. The writer always flushes before a decision.
                    with self.condition:
                        defer = dirty or self.pending > 1 or wait > 60
                    if self.activity:
                        def cancelled(revision=item["revision"]):
                            current, at = self.onset
                            return at if current > revision else None
                        result = self.backend.respond(features, defer=defer, cancelled=cancelled)
                    else:
                        result = self.backend.respond(features, defer=defer)
                else:
                    result = self.backend.respond(features)
                with self.condition:
                    self.pending -= 1
                    if self.closed:
                        return
                self.emit(seq=item["seq"], frame=item["frame"], committed_frame=last, videos=videos, dropped=item["dropped"],
                          vision_ms=round(vision_ms, 2),
                          ready_ms=round(wait, 2), **result)
                videos = 0
                vision_ms = 0
        except Exception as exc:
            with self.condition:
                self.closed = True
            self.abort(exc)

    def close(self):
        with self.condition:
            self.closed = True
            self.onset = self.onset[0]+1, monotonic()
            self.condition.notify()
        self.writer.join()
        self.video.shutdown(cancel_futures=True)
        self.audio.shutdown(cancel_futures=True)


class AudioPackets:
    """Collect five ordered 20 ms samples for one encoder forward per 100 ms."""
    def __init__(self):
        self.index = 0
        self.pcm = bytearray()

    def accept(self, msg):
        import base64
        if msg["op"] != "sample" or msg["index"] != self.index + 1:
            raise ValueError("Invalid sample sequence")
        data = base64.b64decode(msg["audio"], validate=True)
        if len(data) != 640:
            raise ValueError("Invalid sample length")
        self.last = data
        self.pcm.extend(data)
        self.index += 1
        if self.index % 5 == 0:
            audio = base64.b64encode(self.pcm).decode()
            self.pcm.clear()
            return dict(op="audio", frame=msg["frame"], seq=self.index//5, audio=audio)
