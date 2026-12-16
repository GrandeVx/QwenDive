#!/bin/bash
# Called over SSH from the temporary experiment directory after a verified replay.
set -euo pipefail
umask 077
base="$HOME/qwendive-native"
exec 9>"$base/.session.lock"
flock -n 9 || exit 75
profile=${1:-revision}
case "$profile" in
    sync) test -s "$base/revision/speech.pt" ;;
    revision) test -s out/speech.pt ;;
    *) exit 2 ;;
esac
test ! -e "$base/$profile" || { echo "$profile already installed" >&2; exit 1; }
stage=$(mktemp -d "$base/.$profile.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cp out/qwendive "$stage/"
if [[ "$profile" == revision ]]; then cp out/speech.pt "$stage/"; fi
cp native/diagnostics/launch.sh "$stage/run.sh"
mv -Tn "$stage" "$base/$profile"
test ! -e "$stage"
