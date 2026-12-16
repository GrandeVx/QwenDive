# Provare QwenDive

[README](../README.md) · [Installazione](setup.md) · [I 26 esperimenti](../results/README.md)

QwenDive punta a ricostruire in locale le capacità di inferenza in tempo reale che rendono possibile [Skydive](https://openai.com/index/meet-skydive/). Vogliamo che il modello continui a guardare lo schermo e ad ascoltare la voce anche mentre agisce, così da poter cambiare direzione durante un'operazione.

[Freefall](https://github.com/walidboulanouar/freefall#how-it-works) combina trascrizioni parziali, un modello che pianifica le azioni e uno che prende decisioni rapide. In QwenDive studiamo cosa succede all'interno del motore quando un unico modello riceve direttamente voce e immagini. Oggi usiamo Realtime-Venus-Omni sulla Spark. Prepariamo il server, il client Mac e le prove ripetibili in vista di un modello a pesi aperti capace di colmare il divario con [GPT‑6.1 Terra](https://deploymentsafety.openai.com/gpt-6-1-terra/introducing-skydive).

## Sul Mac già configurato

Apri [demo.command](../demo.command) con un doppio clic. Dal terminale puoi anche eseguire `./demo.command studio`.

1. **Offline** apre una pagina con dati inventati. Premi **Play demo** per vedere il puntatore, la scrittura, il clic e la nota. La sequenza è programmata e funziona anche senza Spark.
2. **Studio** apre la stessa pagina con Venus. Aspetta che si attivi **Avvia microfono** e premilo entro 40 secondi. Solo la pagina e l'audio del microfono arrivano alla Spark. Premi **Termina** per uscire.
3. **Desktop** condivide il monitor scelto, incluse le notifiche, e il microfono. Seleziona **Live HD · puntatore**, poi **Condividi e parla**. Il puntatore virtuale lascia libero il tuo mouse. **Fissa risposta** crea una nota locale. **Ferma** interrompe la condivisione.
4. **Doctor** controlla la connessione e i profili senza registrare. **Check** prova i cinque comandi in WebKit senza modello.

## Prima installazione

Dalla radice del progetto, sostituisci l'esempio con una destinazione SSH già verificata. La [guida completa](setup.md) descrive i requisiti della GPU, i file installati e il codice esterno eseguito. Servono circa 20,1 GB per il modello oltre all'immagine Docker.

```sh
bash setup.sh mac
./demo.command check
printf '%s\n' utente@mia-spark > .omni-host
bash setup.sh spark
./demo.command doctor
./demo.command studio
```

## Prova in inglese

Fai una richiesta alla volta e guarda sia il messaggio sia il risultato sulla pagina.

- “How many subscribers are there?”
- “Point to the New task field.”
- “Write Call Alex in the New task field.”
- “Click Add task.”
- “Pin a note saying Call Maya.”

Nella [prova con voce sintetica](../results/studio.md) Venus ha letto 742, ha sbagliato i tre bersagli e ha fissato una nota dal testo errato. Clic e scrittura restano confinati alla pagina fittizia. Sul desktop puoi osservare, indicare e fissare note.

L'audio arriva in pacchetti consecutivi da 20 ms. L'encoder avanza ogni 100 ms e il modello decide se rispondere ogni 500 ms. Le schermate possono cambiare fino a cinque volte al secondo. L'attesa percepita comprende anche il tempo di calcolo e la generazione della risposta. I [risultati sul movimento](../results/flow.md) spiegano perché la latenza mostrata dal pannello può essere molto inferiore all'attesa della risposta.
