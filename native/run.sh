#!/bin/bash
# SSH stdin is the sole media channel. Dropping the connection ends the worker.
set -euo pipefail
cd "$(dirname "$0")"
umask 077
exec 9>.session.lock
if ! flock -n 9; then
    echo '{"event":"busy"}'
    exit 1
fi
exec docker run --rm -i --network none --gpus all --read-only --tmpfs /tmp:rw,size=256m \
    --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/engine:ro" -w /engine \
    --entrypoint /engine/qwendive nvcr.io/nvidia/pytorch:26.07-py3
