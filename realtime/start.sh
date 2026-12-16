#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
mkdir -p run
exec 9>run/start.lock
flock 9
if docker inspect -f '{{.State.Running}}' qwendive-realtime 2>/dev/null | grep -qx true; then exit 0; fi
docker run --name qwendive-realtime -d --rm --gpus all --network none --shm-size=1g \
  --user "$(id -u):$(id -g)" -e HOME=/tmp -e HF_HUB_OFFLINE=1 -e TOKENIZERS_PARALLELISM=false \
  -e PYTHONPATH=/deps:/work -v "$HOME/qwendive-omni/deps:/deps:ro" \
  -v "$HOME/qwendive-venus:/venus:ro" -v "$PWD:/work:ro" -v "$PWD/run:/run/qwendive" \
  nvcr.io/nvidia/pytorch:26.07-py3 python -u /work/service.py
