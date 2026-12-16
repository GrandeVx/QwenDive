#!/bin/bash
# Paired synthetic replay. Both --n1 and --n2 build a temporary decoder probe.
set -euo pipefail
umask 077
if [[ $# -gt 1 || ( $# -eq 1 && "$1" != --n1 && "$1" != --n2 ) ]]; then
    echo "Usage: bash native/diagnostics/fidelity.sh [--n1|--n2]" >&2
    exit 2
fi
mode=${1:-free}
source realtime/host.sh
ssh_spark() { ssh -T -oBatchMode=yes -- "$OMNI_HOST" "$@"; }
mkdir -p results/web
dir=$(mktemp -d results/web/fidelity.XXXXXXXX)
echo "Synthetic replay: $dir"
.venv/bin/python -m native.diagnostics.fixtures "$dir/media"
.venv/bin/python -m native.diagnostics.fidelity "$dir" --media "$dir/media"
remote=$(ssh_spark 'mktemp -d /tmp/qd-fidelity.XXXXXXXX')
[[ "$remote" =~ ^/tmp/qd-fidelity\.[A-Za-z0-9]{8}$ ]]
trap 'ssh_spark "rm -rf -- $remote"' EXIT
COPYFILE_DISABLE=1 tar --no-xattrs -cf - native/diagnostics/{fidelity_reference.py,n1.py,n1.cpp,n2.py,n2.h,build.sh} native/language.h realtime/worker.py -C "$dir" input |
    ssh_spark "cd $remote && mkdir out && tar xf -"
ssh_spark "cd $remote && bash -s -- $mode" <<'REMOTE'
set -eu
exec 9>"$HOME/qwendive-native/.session.lock"
flock -n 9 || { echo "Native session busy" >&2; exit 75; }
docker run --rm --gpus all --network none --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e HF_HUB_OFFLINE=1 -e TOKENIZERS_PARALLELISM=false -e PYTHONPATH=/work/realtime:/deps \
    -v "$HOME/qwendive-omni/deps:/deps:ro" -v "$HOME/qwendive-venus:/venus:ro" \
    -v "$HOME/qwendive-native:/engine:ro" -v "$PWD:/work:ro" -v "$PWD/out:/out" -w /engine \
    --entrypoint bash nvcr.io/nvidia/pytorch:26.07-py3 -ec '
        tools=/work/native/diagnostics
        if [[ "$1" != free ]]; then
            bash "$tools/build.sh" n1
            python -u "$tools/fidelity_reference.py" "$1"
            if [[ "$1" == --n2 ]]; then
                python "$tools/n2.py" --prepare /out
                /out/n1 --n2
            else
                /out/n1
            fi
            python "$tools/n1.py" --export /out/n1.json
            if [[ "$1" == --n2 ]]; then
                python "$tools/n2.py" --export /out/n2.json --n1 /out/n1.json
            fi
        else
            python -u "$tools/fidelity_reference.py"
        fi
    ' bash "$1"
REMOTE
ssh_spark "cat $remote/out/reference.jsonl" > "$dir/reference.jsonl"
.venv/bin/python -m native.diagnostics.fidelity "$dir"
if [[ "$mode" != free ]]; then
    ssh_spark "cat $remote/out/n1.json" > "$dir/n1.json"
    .venv/bin/python -m native.diagnostics.n1 "$dir/n1.json" --comparison "$dir/comparison.json"
fi
if [[ "$mode" == --n2 ]]; then
    ssh_spark "cat $remote/out/n2.json" > "$dir/n2.json"
    .venv/bin/python -m native.diagnostics.n2 "$dir/n2.json" --n1 "$dir/n1.json"
fi
