#!/bin/bash
# Installed under qwendive-native/revision. Share the base model and session lock.
set -euo pipefail
cd "$(dirname "$0")/.."
exec 9>.session.lock
flock -n 9 || { echo '{"event":"busy"}'; exit 1; }
exec docker run --rm -i --network none --gpus all --read-only --tmpfs /tmp:rw,size=256m \
    --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/engine:ro" -w /engine \
    -v "$PWD/revision/speech.pt:/engine/speech.pt:ro" \
    --entrypoint /engine/revision/qwendive nvcr.io/nvidia/pytorch:26.07-py3 --audio-window 5
