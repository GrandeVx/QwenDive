#!/bin/bash
# Run only synthetic inputs in an isolated GPU container on the configured Spark.
set -euo pipefail
cd "$(dirname "$0")/.."
source realtime/host.sh
host=${OMNI_HOST:-qwendive-spark}
output=
fixture=$(mktemp -d)
trap 'rm -f "$fixture/density.json" "$fixture/mel" "$fixture/audio" "$fixture/input.json" "$fixture/media.jsonl" "$fixture/screens.txt"; rmdir "$fixture"' EXIT

if [[ $# == 2 && $1 == --density ]]; then
    output=$2
    mkdir "$output"
    PYTHONPATH=. .venv/bin/python realtime/density_probe.py --media "$fixture/density.json"
elif [[ $# == 2 && ( $1 == --precision || $1 == --audio || $1 == --mel || $1 == --native ) ]]; then
    output=$2
    mkdir "$output"
    .venv/bin/python -m lab.precision_check "$fixture/media.jsonl"
    if [[ $1 == --audio ]]; then touch "$fixture/audio"; fi
    if [[ $1 == --mel ]]; then touch "$fixture/mel"; fi
    if [[ $1 == --native ]]; then
        .venv/bin/python -m lab.native_report --screens "$fixture/screens.txt"
        cp "$fixture/screens.txt" "$output/"
    fi
    cp "$fixture/media.jsonl" "$output/"
elif [[ $# == 0 ]]; then
    .venv/bin/python -m lab.realtime_check --profile-fixture "$fixture/input.json"
else
    echo "Usage: bash realtime/probe.sh [--density|--precision|--audio|--mel|--native NEW_DIRECTORY]" >&2
    exit 2
fi

run_probe() {
    COPYFILE_DISABLE=1 tar --no-xattrs -cf - realtime/{venus,venus_fast,venus_graph,venus_stream,venus_mel,mel_check,density_probe,duplex,audio_probe,gpu_checks,gpu_profile,fp8_probe,low_precision,precision_replay,pipeline}.py omni/{worker,grammar}.py \
        native/{adapter.py,bench.py,motion.py,build.sh,venus_mlp.cu} \
        -C "$fixture" . | ssh -T -oBatchMode=yes -- "$host" '
        set -eu
        lab=$(mktemp -d)
        trap "rm -rf -- \"$lab\"" EXIT
        tar -xf - -C "$lab"
        mkdir "$lab/out"
        gpu() {
            docker run --rm --gpus all --network none --shm-size=1g \
              --user "$(id -u):$(id -g)" -e HOME=/tmp -e HF_HUB_OFFLINE=1 -e TOKENIZERS_PARALLELISM=false \
              -e PYTHONPATH=/deps:/work/omni:/work/realtime -v "$HOME/qwendive-omni/deps:/deps:ro" \
              -v "$HOME/qwendive-venus:/venus:ro" -v "$lab:/work:ro" -v "$lab/out:/out" -w /work/realtime \
              nvcr.io/nvidia/pytorch:26.07-py3 "$@"
        }
        if test -f "$lab/screens.txt"; then
            gpu bash /work/native/build.sh /out >&2
            gpu python -u /work/native/bench.py /work/media.jsonl /out >&2
            gpu bash -ec "cd /work && python -u native/motion.py" >&2
            cd "$lab/out"
            tar -cf - info.json *.jsonl live-*.json
        elif test -f "$lab/density.json"; then
            gpu python -u density_probe.py /work/density.json
        elif test -f "$lab/mel"; then
            gpu env PYTHONPATH=/venus/Realtime-Venus-Omni:/deps:/work/realtime python -u mel_check.py /work/media.jsonl
        elif test -f "$lab/audio"; then
            gpu python -u audio_probe.py /work/media.jsonl
        elif test -f "$lab/media.jsonl"; then
            gpu python -u precision_replay.py /work/media.jsonl /out bf16 fp8 mlp8 fp4 mixed >&2
            tar -C "$lab/out" -cf - bf16.jsonl fp8.jsonl mlp8.jsonl fp4.jsonl mixed.jsonl
        else
            gpu bash -ec "python -m unittest gpu_checks && python -u gpu_profile.py dynamic fixed graphs --fp8"
        fi
    '
}

if [[ -f "$fixture/screens.txt" ]]; then
    run_probe | tar -C "$output" -xf - info.json {torch_bf16,torch_bf16_repeat,cuda_bf16,cuda_w8,torch_mlp8}.jsonl live-{torch_bf16,torch_bf16_repeat,cuda_bf16,cuda_w8}.json
    .venv/bin/python -m lab.native_report "$output" | tee "$output/summary.json"
elif [[ -f "$fixture/density.json" ]]; then
    run_probe | tee "$output/density.log"
    .venv/bin/python -m lab.density_report "$output/density.log" > "$output/summary.json"
elif [[ -f "$fixture/mel" ]]; then
    run_probe | tee "$output/mel.log"
elif [[ -f "$fixture/audio" ]]; then
    run_probe > "$output/traces.log"
    .venv/bin/python -m lab.audio_check "$output/media.jsonl" "$output/traces.log" | tee "$output/summary.json"
elif [[ -n ${output:-} ]]; then
    modes=(bf16.jsonl fp8.jsonl mlp8.jsonl fp4.jsonl mixed.jsonl)
    run_probe | tar -C "$output" -xf - "${modes[@]}"
    .venv/bin/python -m lab.precision_check "$output/media.jsonl" "${modes[@]/#/$output/}"
else
    run_probe
fi
