#!/bin/bash
# Run on the Spark with bash, in an isolated user directory. No source builds.
set -euo pipefail
mkdir -p "$HOME/qwendive-omni/deps"
cd "$HOME/qwendive-omni"
image=nvcr.io/nvidia/pytorch:26.07-py3
docker run --rm --entrypoint python --user "$(id -u):$(id -g)" -e HOME=/tmp \
  -v "$PWD/deps:/deps" "$image" -m pip install --only-binary=:all: --no-deps --target /deps \
  transformers==4.51.0 huggingface_hub==0.36.2 tokenizers==0.21.4 accelerate==1.10.1 \
  sentencepiece==0.2.3 soundfile==0.14.0 regex==2026.12.10 safetensors==0.8.0 \
  librosa==0.11.0 soxr==1.2.0 audioread==3.1.0 lazy_loader==0.6 pooch==1.9.0
