"""Single-window WebKit bridge for the Studio fixture."""
import base64
import json
import os
import select
import subprocess
import time
from contextlib import contextmanager, suppress
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class WebKit:
    def __init__(self, process):
        self.process = process

    def request(self, command=None):
        # One small command in flight. Bound the entire reply, including partial lines.
        if command:
            self.process.stdin.write((command + "\n").encode())
        deadline = time.monotonic() + 30
        pipe = self.process.stdout
        data = bytearray()
        while not data.endswith(b"\n"):
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([pipe], [], [], remaining)[0]:
                self.process.kill()  # A late reply could be mistaken for the next command's.
                raise TimeoutError(f"WebKit timed out on {command or 'startup'}")
            chunk = os.read(pipe.fileno(), 65536)
            if not chunk:
                raise EOFError("WebKit closed its output")
            data.extend(chunk)
        reply = data[:-1].decode()
        if reply.startswith("ERROR "):
            raise RuntimeError(reply)
        return reply

    def png(self):
        return base64.b64decode(self.request("PNG"), validate=True)

    def size(self):
        return tuple(json.loads(self.request("SIZE")))

    def state(self):
        return json.loads(self.request("STATE"))

    def click(self, x, y):
        if self.request(f"CLICK {x} {y}") != "OK":
            raise RuntimeError("WebKit click failed")

    def reload(self):
        if self.request("RELOAD") != "OK":
            raise RuntimeError("WebKit reload failed")


@contextmanager
def webkit(url, width, height):
    env = os.environ.copy()
    env.pop("SDKROOT", None)
    args = ["swift", str(ROOT / "mac/web_fixture.swift"), url, str(width), str(height)]
    with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                          bufsize=0, env=env) as process:
        try:
            browser = WebKit(process)
            if browser.request() != "READY":
                raise RuntimeError("WebKit failed to start")
            yield browser
        finally:
            with suppress(BrokenPipeError):
                process.stdin.write(b"QUIT\n")
            process.stdin.close()
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
