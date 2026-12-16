#!/bin/bash
set -eu
torch=/usr/local/lib/python3.12/dist-packages/torch
compile() {
    g++ -std=c++20 -O2 -pthread -I"$torch/include" -I"$torch/include/torch/csrc/api/include" \
        -I/usr/local/cuda/include "$@" -L"$torch/lib" -L/usr/local/cuda/lib64 \
        -Wl,-rpath,"$torch/lib" -Wl,-rpath,/engine -L/engine -l:venus_mlp.so \
        -ltorch -ltorch_cpu -ltorch_cuda -lc10_cuda -lc10 -lcudart -lpng
}
compile /work/native/diagnostics/probe.cpp -o /out/probe
compile -DQD_TRACE_LOGITS /work/native/main.cpp -o /out/trace
