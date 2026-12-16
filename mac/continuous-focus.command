#!/bin/zsh
set -eu
cd "${0:A:h:h}"
source realtime/host.sh
print "Qwen · Fatture di prova · 3 minuti · Ctrl-C per fermare"
print "Il Mac invia alla Spark schermate e trascrizioni. L’audio resta sul Mac."
print "Attendi «Microfono attivo». Durante la frase vedrai solo anteprime."
print "Di’ «poi» per aggiungere un passo, «fermati» per annullare."
print "Se Qwen si blocca, di’ «continua». Se compare una domanda, rispondi a voce."
print "Chiedi a Qwen di annotare un dato visibile, spostare la nota o cancellarla."
exec .venv/bin/python -m lab.continuous --mic --seconds 180 --dialogue
