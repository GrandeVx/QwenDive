#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
print "MiniCPM-o conversazionale · 30 secondi · Ctrl-C per fermare"
print "Attendi «Microfono attivo». La Spark riceverà voce e immagini del gestionale fittizio."
print "I clic sono sperimentali e limitati alla finestra di test."
exec .venv/bin/python -m lab.conversation_check --mic
