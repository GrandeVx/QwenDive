#!/bin/bash
# Add the synchronized worker beside a provisioned speech revision installation.
set -euo pipefail
cd "$(dirname "$0")/.."
source realtime/host.sh
profile=${1:-sync}
case "$profile" in sync|dialogue|dialogue-1s) ;; *) exit 2 ;; esac
ssh_spark() { ssh -T -oBatchMode=yes -- "$OMNI_HOST" "$@"; }
dir=$(ssh_spark 'umask 077; mktemp -d /tmp/qd-sync.XXXXXXXX')
[[ "$dir" =~ ^/tmp/qd-sync\.[A-Za-z0-9]{8}$ ]]
trap 'ssh_spark "rm -rf -- $dir"' EXIT
COPYFILE_DISABLE=1 tar --no-xattrs -cf - native/{*.h,main.cpp,diagnostics/{build,activate,launch}.sh} |
    ssh_spark "cd $dir && tar xf -"
ssh_spark "cd $dir && bash -s -- $profile" <<'REMOTE'
set -eu
test -s "$HOME/qwendive-native/revision/speech.pt"
mkdir out
docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp \
    -v "$HOME/qwendive-native:/engine:ro" -v "$PWD:/work:ro" -v "$PWD/out:/out" \
    --entrypoint bash nvcr.io/nvidia/pytorch:26.07-py3 /work/native/diagnostics/build.sh sync
bash native/diagnostics/activate.sh "$1"
REMOTE
