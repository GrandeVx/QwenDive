#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
if ! curl --silent --fail --max-time 3 http://127.0.0.1:18895/v1/models >/dev/null; then
  print -u2 "La Spark non risponde sulla porta locale 18895. Verifica il tunnel e riprova."
  exit 1
fi
exec .venv/bin/python -m lab.invoice_check --voice --intent
