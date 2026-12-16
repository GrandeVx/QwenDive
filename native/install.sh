#!/bin/bash
# New, private, on-demand worker. Never overwrite another installation.
set -euo pipefail
cd "$(dirname "$0")/.."
source realtime/host.sh
ssh_cmd=(ssh -T -o BatchMode=yes -- "$OMNI_HOST")
dir=$("${ssh_cmd[@]}" 'set -eu; test ! -e "$HOME/qwendive-native" || { echo "qwendive-native already installed" >&2; exit 1; }; umask 077; mktemp -d "$HOME/.qwendive-native.XXXXXXXX"')
[[ $dir =~ ^/[a-zA-Z0-9_./-]+/\.qwendive-native\.[a-zA-Z0-9]{8}$ ]] || exit 1
trap '"${ssh_cmd[@]}" "rm -rf -- $dir"' EXIT
COPYFILE_DISABLE=1 tar -cf - native realtime/*.py omni/{worker,grammar}.py |
    "${ssh_cmd[@]}" "cd $dir && tar -xf - && mkdir -m 700 out"
"${ssh_cmd[@]}" "cd $dir && bash -s" <<'REMOTE'
set -eu
image=nvcr.io/nvidia/pytorch:26.07-py3
docker run --rm --gpus all --network none --shm-size=1g \
    --user "$(id -u):$(id -g)" -e HOME=/tmp -e HF_HUB_OFFLINE=1 -e TOKENIZERS_PARALLELISM=false \
    -e PYTHONPATH=/deps:/work/omni:/work/realtime:/work/native \
    -v "$HOME/qwendive-omni/deps:/deps:ro" -v "$HOME/qwendive-venus:/venus:ro" \
    -v "$PWD:/work:ro" -v "$PWD/out:/out" -w /work --entrypoint bash "$image" \
    -ec 'bash native/compile.sh /out && python native/export.py'
cp native/run.sh out/
docker run --rm --gpus all --network none --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$PWD/out:/engine:ro" -w /engine --entrypoint /engine/qwendive "$image"
mv -Tn out "$HOME/qwendive-native"
test ! -e out
REMOTE
