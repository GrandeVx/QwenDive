"""A private WebDriver session for local test fixtures."""

import base64
import json
import socket
import subprocess
import time
from contextlib import contextmanager, suppress
from http.client import HTTPConnection
from pathlib import Path
from tempfile import TemporaryFile
from typing import Iterator


_ROOT = Path(__file__).resolve().parent.parent / "fixtures"
_FIXTURES = {(_ROOT / name / "index.html").as_uri() for name in ("accounts", "invoices")}


def _request(port, method, path, body=None, timeout=30):
    connection = HTTPConnection("127.0.0.1", port, timeout=timeout)
    try:
        connection.request(method, path, None if body is None else json.dumps(body),
                           {"Content-Type": "application/json"})
        response = connection.getresponse()
        raw = response.read().decode()
        if not 200 <= response.status < 300:
            raise RuntimeError(f"safaridriver HTTP {response.status}: {raw}")
        return json.loads(raw)["value"]
    finally:
        connection.close()


def _wait(driver, port):
    deadline = time.monotonic() + 10
    while driver.poll() is None:
        if time.monotonic() >= deadline:
            raise TimeoutError("safaridriver did not start within 10 seconds")
        try:
            status = _request(port, "GET", "/status", timeout=1)
        except ConnectionRefusedError:
            time.sleep(0.05)
            continue
        if not status["ready"]:
            raise RuntimeError(status["message"])
        return
    raise RuntimeError(f"safaridriver exited with code {driver.returncode}")


class _Browser:
    def __init__(self, port, session, url):
        self._port = port
        self._path = "/session/" + session
        self._url = url

    def _command(self, method, path, body=None):
        if _request(self._port, "GET", self._path + "/url") != self._url:
            raise RuntimeError("Safari left the requested local fixture")
        return _request(self._port, method, self._path + path, body)

    def png(self) -> bytes:
        return base64.b64decode(self._command("GET", "/screenshot"), validate=True)

    def click(self, x: int, y: int) -> None:
        if type(x) is not int or type(y) is not int:
            raise TypeError("Expected integer CSS coordinates")
        self._command("POST", "/actions", {"actions": [{
            "type": "pointer", "id": "mouse", "parameters": {"pointerType": "mouse"},
            "actions": [
                {"type": "pointerMove", "origin": "viewport", "duration": 0, "x": x, "y": y},
                {"type": "pointerDown", "button": 0},
                {"type": "pointerUp", "button": 0},
            ],
        }]})

    def state(self) -> dict:
        """Read the fixture snapshot only for post-run scoring."""
        return self._command("POST", "/execute/sync", {"script": "return window.snapshot()", "args": []})

    def reload(self) -> None:
        self._command("POST", "/refresh", {})

    def size(self) -> tuple[int, int]:
        return tuple(self._command("POST", "/execute/sync", {
            "script": "return [window.innerWidth, window.innerHeight]", "args": [],
        }))


@contextmanager
def safari(url: str, width: int, height: int) -> Iterator[_Browser]:
    if url.partition("?")[0] not in _FIXTURES or "#" in url or not url.isprintable():
        raise ValueError("Expected a local test fixture URL with an optional query")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    with TemporaryFile() as log:
        driver = subprocess.Popen(["/usr/bin/safaridriver", "-p", str(port)],
                                  stdout=log, stderr=subprocess.STDOUT)
        try:
            try:
                _wait(driver, port)
                session = _request(port, "POST", "/session", {
                    "capabilities": {"alwaysMatch": {"browserName": "safari", "platformName": "macOS"}},
                })["sessionId"]
            except Exception as error:
                log.seek(0)
                diagnostic = log.read().decode(errors="replace").strip()
                if diagnostic:
                    raise RuntimeError(f"{error}\n{diagnostic}") from error
                raise

            path = "/session/" + session
            try:
                _request(port, "POST", path + "/window/rect", {"width": width, "height": height})
                _request(port, "POST", path + "/url", {"url": url})
                yield _Browser(port, session, url)
            except BaseException:
                with suppress(Exception):
                    _request(port, "DELETE", path, timeout=3)
                raise
            else:
                _request(port, "DELETE", path, timeout=3)
        finally:
            if driver.poll() is None:
                driver.terminate()
                try:
                    driver.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    driver.kill()
                    driver.wait()
