"""SSH stdio bridge to a private Spark socket, starting the idle worker on demand."""
import os
import socket
import select
import subprocess
import sys
import time
from pathlib import Path

os.chdir(Path(__file__).resolve().parent)
subprocess.run(["bash", "start.sh"], check=True, stdout=sys.stderr)
with socket.socket(socket.AF_UNIX) as conn:
    for attempt in range(420):
        try:
            conn.connect("run/engine.sock")
            break
        except (FileNotFoundError, ConnectionRefusedError):
            if attempt % 10 == 9:
                subprocess.run(["docker", "inspect", "qwendive-realtime"], check=True,
                               stdout=subprocess.DEVNULL)
            time.sleep(1)
    else:
        sys.exit("Model startup timed out")
    # Packets may arrive in either direction while a response is being decoded.
    while True:
        ready, _, _ = select.select([conn, sys.stdin], [], [])
        if conn in ready:
            data = conn.recv(65536)
            if not data:
                break
            sys.stdout.buffer.write(data)
            sys.stdout.buffer.flush()
        if sys.stdin in ready:
            data = os.read(sys.stdin.fileno(), 65536)
            if not data:
                break
            conn.sendall(data)
