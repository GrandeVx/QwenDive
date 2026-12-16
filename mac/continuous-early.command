#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
print "Prova sperimentale · Clic durante il parlato · Solo gestionale fittizio"
print "Attendi «Microfono attivo». Durata 60 s. Ctrl-C per fermare."
print "La Spark riceve trascrizioni e schermate del gestionale. Nessun audio."
print "Qwen può fare un clic prima che tu finisca la frase. I clic già inviati non si possono annullare."
exec .venv/bin/python -m lab.continuous --mic --seconds 60 --early --images 6 --preview-ms 960
