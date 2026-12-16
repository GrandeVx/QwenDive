#!/bin/bash
set -euo pipefail
out=${1:?output directory required}
here=$(dirname "$0")
torch=/usr/local/lib/python3.12/dist-packages/torch
bash "$here/build.sh" "$out"
g++ -std=c++20 -O2 -pthread -I"$torch/include" -I"$torch/include/torch/csrc/api/include" \
    -I/usr/local/cuda/include "$here/main.cpp" -L"$torch/lib" -L/usr/local/cuda/lib64 \
    -Wl,-rpath,"$torch/lib" -Wl,-rpath,'$ORIGIN' -L"$out" -l:venus_mlp.so \
    -ltorch -ltorch_cpu -ltorch_cuda -lc10_cuda -lc10 -lcudart -lpng -o "$out/qwendive"
