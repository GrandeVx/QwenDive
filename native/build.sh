#!/bin/bash
# Called inside an isolated NVIDIA container. Output directory must already exist.
set -euo pipefail
nvcc -std=c++17 -O3 -arch=sm_121 --shared --cudart=shared -Xcompiler=-fPIC \
    "$(dirname "$0")/venus_mlp.cu" -o "${1:?output directory required}/venus_mlp.so"
