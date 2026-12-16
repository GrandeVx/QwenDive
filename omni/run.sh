#!/bin/bash
set -eu
cd "$HOME/qwendive-omni"
exec docker run --rm -i --gpus all --network none --shm-size=1g --user "$(id -u):$(id -g)" \
  -e HOME=/tmp -e HF_HUB_OFFLINE=1 -e TOKENIZERS_PARALLELISM=false -e PYTHONPATH=/deps \
  -v "$PWD/model:/model:ro" -v "$PWD/deps:/deps:ro" -v "$PWD/work:/work:ro" \
  nvcr.io/nvidia/pytorch:26.07-py3 python -u /work/worker.py "$@"
