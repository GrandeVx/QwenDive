#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
if ! curl --silent --fail --max-time 3 http://127.0.0.1:18895/v1/models >/dev/null; then
  print -u2 "La Spark non risponde sulla porta locale 18895. Verifica il tunnel e riprova."
  exit 1
fi
print "Avvio microfono per 60 secondi. Solo gestionale di prova. Ctrl-C per fermare."
print "Audio locale sul Mac. Trascrizioni parziali e schermate della demo inviate alla Spark."
exec .venv/bin/python -m lab.live_voice --mic
