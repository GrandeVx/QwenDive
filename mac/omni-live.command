#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
print "MiniCPM-o sulla Spark · Solo gestionale di prova. Ctrl-C per fermare."
print "Dopo il caricamento, per 20 secondi la Spark riceverà voce e immagini della finestra di test."
print "Attendi il messaggio «Microfono attivo». I clic sperimentali possono essere imprecisi."
exec .venv/bin/python -m lab.omni_check --mic --seconds 20 --grammar --execute
