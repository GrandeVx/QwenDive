#!/bin/bash
# Paired synthetic replay on an already provisioned Spark, without a build.
set -euo pipefail
umask 077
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
COPYFILE_DISABLE=1 tar --no-xattrs -cf - native/diagnostics/fidelity_reference.py realtime/worker.py -C "$dir" input |
    ssh_spark "cd $remote && mkdir out && tar xf -"
ssh_spark "cd $remote && bash -s" <<'REMOTE'
set -eu
exec 9>"$HOME/qwendive-native/.session.lock"
flock -n 9 || { echo "Native session busy" >&2; exit 75; }
docker run --rm --gpus all --network none --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e HF_HUB_OFFLINE=1 -e TOKENIZERS_PARALLELISM=false -e PYTHONPATH=/work/realtime:/deps \
    -v "$HOME/qwendive-omni/deps:/deps:ro" -v "$HOME/qwendive-venus:/venus:ro" \
    -v "$HOME/qwendive-native:/engine:ro" -v "$PWD:/work:ro" -v "$PWD/out:/out" -w /engine \
    --entrypoint python nvcr.io/nvidia/pytorch:26.07-py3 -u /work/native/diagnostics/fidelity_reference.py
REMOTE
ssh_spark "cat $remote/out/reference.jsonl" > "$dir/reference.jsonl"
.venv/bin/python -m native.diagnostics.fidelity "$dir"
