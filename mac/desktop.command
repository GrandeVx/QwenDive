#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
umask 077
mkdir -p results/web/realtime
trace=$(mktemp "$PWD/results/web/realtime/desktop-XXXXXXXX")
print "QwenDive · Seleziona un monitor nel pannello e premi Condividi e parla."
print "Solo metriche tecniche in $trace"
exec .venv/bin/python -u desktop.py >"$trace"
