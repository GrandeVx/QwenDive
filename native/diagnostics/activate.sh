#!/bin/bash
# Called over SSH from the temporary experiment directory after a verified replay.
set -euo pipefail
umask 077
base="$HOME/qwendive-native"
exec 9>"$base/.session.lock"
flock -n 9 || exit 75
profile=${1:-revision}
case "$profile" in
    sync|dialogue|dialogue-1s) test -s "$base/revision/speech.pt" ;;
    revision) test -s out/speech.pt ;;
    *) exit 2 ;;
esac
test ! -e "$base/$profile" || { echo "$profile already installed" >&2; exit 1; }
stage=$(mktemp -d "$base/.$profile.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cp out/qwendive "$stage/"
if [[ "$profile" == revision ]]; then cp out/speech.pt "$stage/"; fi
if [[ "$profile" == dialogue || "$profile" == dialogue-1s ]]; then
    # Encode the stock Venus conversation prefix with the installed checkpoint.
    docker run --rm --network none --user "$(id -u):$(id -g)" -e HOME=/tmp -e PYTHONPATH=/deps \
        -v "$HOME/qwendive-omni/deps:/deps:ro" -v "$HOME/qwendive-venus:/venus:ro" \
        --entrypoint python nvcr.io/nvidia/pytorch:26.07-py3 -c '
from tokenizers import Tokenizer
tok = Tokenizer.from_file("/venus/Realtime-Venus-Omni/tokenizer.json")
print(*tok.encode("<|im_start|>system\nStreaming Omni Conversation.<|im_end|>", add_special_tokens=False).ids)
' > "$stage/prompt"
fi
cp native/diagnostics/launch.sh "$stage/run.sh"
mv -Tn "$stage" "$base/$profile"
test ! -e "$stage"
