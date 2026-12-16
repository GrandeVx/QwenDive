"""Acoustic timing only. All audio still goes to Venus, including interruptions."""
from array import array


class Activity:
    """Mono PCM16 at 16 kHz. Require 60 ms of energy, release after 160 ms."""
    def __init__(self):
        self.active = False
        self.loud = self.quiet = self.revision = self.voiced = 0

    def feed(self, pcm):
        if len(pcm) % 640:
            raise ValueError("Expected complete 20 ms frames")
        before = self.revision
        for offset in range(0, len(pcm), 640):
            samples = array("h", pcm[offset:offset+640])
            if sum(v*v for v in samples) >= 200**2 * len(samples):
                self.loud += 1
                self.quiet = 0
                if not self.active and self.loud >= 3:
                    self.active = True
                    self.revision += 1
                    self.voiced = self.loud
                elif self.active:
                    self.voiced += 1
            else:
                self.loud = 0
                self.quiet += 1
                if self.quiet >= 8:
                    self.active = False
        return self.revision != before


class TurnGate:
    """Allow one answer per acoustic turn, preserving the decoder's KV history."""
    def __init__(self):
        self.activity = Activity()
        self.pending = False

    def before(self, duplex, pcm):
        onset = self.activity.feed(pcm)
        if onset:
            self.pending = True
        interrupted = onset and not duplex.current_turn_ended
        if interrupted:
            duplex.current_turn_ended = True
        # The pinned decoder otherwise converts a mid-answer listen into speech.
        listen = self.activity.active or not self.pending or interrupted
        duplex.force_listen_count = duplex._streaming_generate_count + int(listen)
        return dict(interrupted=interrupted, forced_listen=listen, voice=self.activity.active)

    def after(self, result):
        if result["end"]:
            self.pending = False


class AudioUnit:
    """One provisional Venus unit, with up to five 100 ms speech tokens."""
    def __init__(self, early=False):
        self.early = early
        self.count = 0
        self.waiting = False

    def advance(self, gate, duplex, raw):
        revision = gate.activity.revision
        flags = gate.before(duplex, raw)
        self.count += 1
        if not self.early:
            self.count %= 5
            return self.count == 0, flags
        if revision != gate.activity.revision:
            self.waiting = True
        # The existing gate detects release at 160 ms. Give a brief pause
        # another 100 ms before allowing the first prediction of a turn.
        released = self.waiting and not flags["forced_listen"] and gate.activity.quiet >= 13
        if released:
            self.waiting = False
        elif self.waiting:
            flags["forced_listen"] = True
        close = self.count == 5 or released or flags["interrupted"]
        if close:
            self.count = 0
        return close, flags


class TurnWatch:
    """Bound unproductive generation without resetting the conversation or replaying audio."""
    def __init__(self):
        self.revision = 0
        self.decisions = self.empty = 0
        self.started = False
        self.phase = "idle"

    def before(self, gate, flags, close):
        if self.revision != gate.activity.revision:
            self.revision = gate.activity.revision
            self.decisions = self.empty = 0
            self.started = False
            self.phase = "voice"
        if gate.activity.active:
            self.phase = "voice"
        elif gate.pending and not self.started and self.phase != "retry":
            self.phase = "thinking"
        if close and not flags["forced_listen"]:
            self.decisions += 1
            if self.decisions == 4 and not self.started and gate.activity.voiced >= 10:
                self.phase = "retry"
                return True
        return False

    def after(self, gate, duplex, reply, flags, close):
        if close and not flags["forced_listen"] and "revoked" not in reply:
            visible = bool(reply["text"].strip())
            self.started |= visible
            self.empty = 0 if visible else self.empty + 1
            if reply["end"] and not self.started and self.decisions < 4:
                # The checkpoint can close an empty turn. Allow one retry.
                reply["end"] = False
            if reply["end"]:
                self.phase = "idle" if self.started else "silent"
            elif (self.empty >= (2 if self.started else 6) or self.decisions >= 24):
                # Native generation already committed </unit>. Release its
                # speak latch at this boundary, retaining all prior user input.
                duplex.current_turn_ended = True
                gate.pending = False
                self.phase = "stalled" if self.started else "silent"
            elif self.started:
                self.phase = "answer"
        reply["phase"] = self.phase
