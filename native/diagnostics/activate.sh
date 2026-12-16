#!/bin/bash
# Called over SSH from the temporary experiment directory after a verified replay.
set -euo pipefail
umask 077
base="$HOME/qwendive-native"
exec 9>"$base/.session.lock"
flock -n 9 || exit 75
test ! -e "$base/revision" || { echo "Revision already installed" >&2; exit 1; }
stage=$(mktemp -d "$base/.revision.XXXXXXXX")
trap 'rm -rf -- "$stage"' EXIT
cp out/{speech.pt,qwendive} "$stage/"
cp native/diagnostics/launch.sh "$stage/run.sh"
mv -Tn "$stage" "$base/revision"
test ! -e "$stage"
