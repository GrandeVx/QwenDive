#!/bin/bash
set -eu
cd "$(dirname "$0")"
umask 077
source realtime/host.sh
mode=${1:-}
if [[ -z "$mode" ]]; then
    printf '\nQwenDive  /  Experimental realtime inference\n\n'
    printf 'S  Synchronized session · conversation or approved Mac control (GB10)\n'
    printf '1  Offline Studio · interactive replay, no hardware or permissions\n'
    printf '\nOther experiments and checks\n'
    printf '2  Live Studio · microphone and the fictional page only\n'
    printf '3  Desktop · microphone and one display, observation only\n'
    printf '4  Check installation · no recording\n'
    printf '5  Test Studio actions · no model or microphone\n\n'
    printf '6  Native Studio · GB10 C++/CUDA\n7  Native Desktop · GB10 C++/CUDA\n8  Control Mac · approve each real click or field edit\n\n'
    read -r -p "Select [1] " mode
fi
case "${mode:-1}" in
    s|S|sync) export QWENDIVE_NATIVE=1 QWENDIVE_CONTROL=1 QWENDIVE_SYNC=1; mode=desktop ;;
    8|native-actions) export QWENDIVE_NATIVE=1 QWENDIVE_CONTROL=1; mode=desktop ;;
    6|native-studio) export QWENDIVE_NATIVE=1; mode=studio ;;
    7|native-desktop) export QWENDIVE_NATIVE=1; mode=desktop ;;
    1|offline) exec open fixtures/studio/index.html ;;
    2|studio|3|desktop|4|doctor|5|check) ;;
    *) echo "Use sync, offline, studio, desktop, native-studio, native-desktop, native-actions, doctor or check."; exit 2 ;;
esac
if [[ ! -x .venv/bin/python ]]; then
    echo "Run bash setup.sh mac in the project directory first."
    exit 1
fi
case "$mode" in
    3|desktop) exec mac/desktop.command ;;
    4|doctor) exec bash setup.sh doctor ;;
    5|check) exec .venv/bin/python studio.py --check ;;
esac
mkdir -p results/web/realtime
trace=$(mktemp "$PWD/results/web/realtime/studio-XXXXXXXX")
echo "Studio · $OMNI_HOST · microphone stays off until you press Avvia microfono."
echo "Local metrics only in $trace"
exec .venv/bin/python -u studio.py > "$trace"
