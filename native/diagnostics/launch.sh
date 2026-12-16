#!/bin/bash
# Both profiles share the base model, session lock and variable-length speech graph.
set -euo pipefail
profile=$(basename "$(dirname "$0")")
case "$profile" in
    revision) args=(--audio-window 5) ;;
    sync) args=(--sync-media) ;;
    *) exit 2 ;;
esac
cd "$(dirname "$0")/.."
exec 9>.session.lock
flock -n 9 || { echo '{"event":"busy"}'; exit 1; }
exec docker run --rm -i --network none --gpus all --read-only --tmpfs /tmp:rw,size=256m \
    --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/engine:ro" -w /engine \
    -v "$PWD/revision/speech.pt:/engine/speech.pt:ro" \
    --entrypoint "/engine/$profile/qwendive" nvcr.io/nvidia/pytorch:26.07-py3 "${args[@]}"
