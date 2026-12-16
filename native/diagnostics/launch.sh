#!/bin/bash
# All profiles share the base model, session lock and variable-length speech graph.
set -euo pipefail
profile=$(basename "$(dirname "$0")")
mounts=()
case "$profile" in
    revision) args=(--audio-window 5) ;;
    sync) args=(--sync-media) ;;
    dialogue|dialogue-1s)
        args=("--sync-$profile")
        mounts=(-v "$HOME/qwendive-native/$profile/prompt:/engine/actions:ro")
        ;;
    *) exit 2 ;;
esac
cd "$(dirname "$0")/.."
exec 9>.session.lock
flock -n 9 || { echo '{"event":"busy"}'; exit 1; }
exec docker run --rm -i --network none --gpus all --read-only --tmpfs /tmp:rw,size=256m \
    --user "$(id -u):$(id -g)" -e HOME=/tmp -v "$PWD:/engine:ro" -w /engine \
    -v "$PWD/revision/speech.pt:/engine/speech.pt:ro" \
    "${mounts[@]}" --entrypoint "/engine/$profile/qwendive" nvcr.io/nvidia/pytorch:26.07-py3 "${args[@]}"
