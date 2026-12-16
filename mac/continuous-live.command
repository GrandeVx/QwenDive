#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
print "Parakeet sul Mac · Qwen4 sulla Spark via SSH · Gestionale fittizio"
print "Attendi «Microfono attivo». Durata 60 s. Ctrl-C per fermare."
print "La Spark riceve trascrizioni e schermate del gestionale. Nessun audio."
print "Il punto arancione è un'anteprima. Clic automatici dopo la pausa."
exec .venv/bin/python -m lab.continuous --mic --seconds 60
