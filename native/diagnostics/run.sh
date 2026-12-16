#!/bin/bash
# From the repository root on the Mac. Requires both provisioned Venus runtimes.
set -euo pipefail
umask 077
mode=${1:-logits}
case "$mode" in logits|revision) ;; *) echo "Use logits or revision [--install]" >&2; exit 2 ;; esac
if [[ $# -gt 1 && ( "$mode" != revision || "$2" != --install || $# -gt 2 ) ]]; then exit 2; fi
source realtime/host.sh
ssh_spark() { ssh -T -oBatchMode=yes -- "$OMNI_HOST" "$@"; }
mkdir -p results/web
local_dir=$(mktemp -d results/web/"$mode".XXXXXXXX)
echo "Synthetic replay: $local_dir"
.venv/bin/python -m native.diagnostics.fixtures "$local_dir/media"
remote=$(ssh_spark 'mktemp -d /tmp/qd-logits.XXXXXXXX')
[[ "$remote" =~ ^/tmp/qd-logits\.[A-Za-z0-9]{8}$ ]]
trap 'ssh_spark "rm -rf -- $remote"' EXIT
COPYFILE_DISABLE=1 tar --no-xattrs -cf - native/{*.h,main.cpp,actions.txt,export.py,adapter.py,diagnostics/*.{cpp,py,sh}} omni/{worker,grammar}.py realtime/*.py -C "$local_dir" media |
    ssh_spark "cd $remote && mkdir out && tar xf -"
ssh_spark "cd $remote && bash -s -- $mode" <<'REMOTE'
set -eu
exec 9>"$HOME/qwendive-native/.session.lock"
flock -n 9 || { echo "Native session busy" >&2; exit 75; }
docker run --rm --gpus all --network none --user "$(id -u):$(id -g)" \
    -e HOME=/tmp -e HF_HUB_OFFLINE=1 -e TOKENIZERS_PARALLELISM=false -e MODE="$1" -e PYTHONPATH=/work/omni:/work/realtime:/work/native:/work:/deps \
    -v "$HOME/qwendive-omni/deps:/deps:ro" -v "$HOME/qwendive-venus:/venus:ro" \
    -v "$HOME/qwendive-native:/engine:ro" -v "$PWD:/work:ro" -v "$PWD/out:/out" -w /engine \
    --entrypoint /bin/bash nvcr.io/nvidia/pytorch:26.07-py3 -ec '
        bash /work/native/diagnostics/build.sh "$MODE"
        if [[ "$MODE" == revision ]]; then
            python -u /work/native/diagnostics/revision_export.py
            cd /out
            ln -s /engine/{geometry,mel.bin,vision.pt,language,weights.bin,vocab,actions} .
            /out/revision
            /out/probe revision
            python -u /work/native/diagnostics/revision.py
            exit 0
        fi
        python -u /work/native/diagnostics/reference.py
        python -u /work/native/diagnostics/audio.py
        /out/probe
        python -u /work/native/diagnostics/free.py
    '
REMOTE
ssh_spark "cd $remote/out && tar cf - *.jsonl" | tar -xf - -C "$local_dir"
if [[ "$mode" == revision ]]; then
    .venv/bin/python -m native.diagnostics.revision "$local_dir"
    if [[ "${2:-}" == --install ]]; then
        ssh_spark "cd $remote && bash native/diagnostics/activate.sh"
    fi
else
    .venv/bin/python -m native.diagnostics.report "$local_dir"
fi
