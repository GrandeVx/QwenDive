#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
if ! curl --silent --fail --max-time 3 http://127.0.0.1:18895/v1/models >/dev/null; then
  print -u2 "La Spark non risponde sulla porta locale 18895. Verifica il tunnel e riprova."
  exit 1
fi
print "Parakeet v3 sul Mac · Qwen4 sulla Spark · Solo gestionale di prova"
print "Attendi «Microfono attivo». Per 60 secondi la Spark riceverà trascrizioni e schermate del gestionale."
print "I clic partono dopo una pausa. Ctrl-C per fermare."
exec .venv/bin/python -m lab.live_voice --mic --stt parakeet --conversation --seconds 60
