#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
print "Qwen · Hotel Riva 19 · Dati fittizi · 3 minuti · Ctrl-C per fermare"
print "Il Mac invia alla Spark schermate e trascrizioni. L’audio resta sul Mac."
print "Attendi «Microfono attivo». Di’ «poi» per aggiungere un passo, «fermati» per annullare."
print "Se Qwen si blocca, di’ «continua». Se compare una domanda, rispondi a voce."
print "Prova «Segnati il nome della terza persona», «Sposta la nota in basso a sinistra», «Cancella la nota»."
exec .venv/bin/python -m lab.continuous --mic --seconds 180 --dialogue --app hotel
