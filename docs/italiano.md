# Provare QwenDive

[README](../README.md) · [Installazione](setup.md) · [I 30 esperimenti](../results/README.md)

QwenDive nasce per costruire un **motore di inferenza audio-video in tempo reale** ispirato al [lavoro di OpenAI su Skydive](https://openai.com/index/meet-skydive/). L'obiettivo è dare a un unico modello accesso continuo a ciò che vedi e dici, anche mentre risponde o agisce. Il client Mac serve a misurare il comportamento del motore. Oggi usiamo Realtime-Venus-Omni sulla Spark, in vista di un modello a pesi aperti capace di colmare il divario con [GPT‑6.1 Terra](https://deploymentsafety.openai.com/gpt-6-1-terra/introducing-skydive).

## Chi interpreta la richiesta?

Se dici «le fatture di marzo» e poi «anzi, solo quelle pagate», spetta al modello conservare marzo e cambiare lo stato. [Open Skydive](https://github.com/Valen-Team/open-skydive/blob/main/desktop/voice-flow.mjs) usa anche espressioni regolari in inglese e mandarino per decidere quando anticipare un passo. Ogni lingua e ogni nuova formulazione richiedono di estendere quelle regole. Nei profili live di Venus l'audio arriva al modello senza trascrizione intermedia, dizionari di comandi o regex per interpretare il parlato. Il software controlla il formato delle azioni, le coordinate e la validità della schermata. Le capacità linguistiche dipendono dal modello. Oggi le prove si concentrano sull'inglese.

## Parlare con Venus

Dopo aver [installato i due profili sincronizzati](../native/README.md#synchronized-mac-control), apri [il launcher](../mac/native-sync.command). **Conversazione · Solo lettura** invia alla Spark il monitor scelto e la voce quando premi **Condividi e parla**. Fai domande in inglese. Le risposte sono testuali. Puoi fissarle a mano sul monitor. Per passare alle azioni, premi **Ferma** e seleziona **Controllo Mac · Sincronizzato**. Il cambio inizia una nuova conversazione.

Il pannello cancella la frase precedente quando rileva nuova voce. Dopo tre secondi di audio senza voce e senza testo mostra **Nessuna risposta**. Un frammento che Venus lascia in sospeso viene segnalato come **Risposta interrotta**. Una risposta tardiva può ancora arrivare. **Nuovo contesto** azzera la memoria del modello su richiesta.

## Controllare le app del Mac

Apri [Controllo Mac](../mac/native-actions.command) e scegli il monitor. Per Terminale abilita **Registrazione schermo**, **Microfono** e **Accessibilità** in Impostazioni di Sistema → Privacy e sicurezza. Premi **Condividi e parla**. La Spark riceve la voce e l’intero monitor. Scegli un display senza informazioni sensibili.

Puoi dire “Click the search field” oppure “Write Lisbon in the search field”. Il cerchio rosa mostra il bersaglio. Controlla la posizione e il testo prima di scegliere **Esegui clic** o **Sostituisci testo**. La scrittura sostituisce tutto il valore di un campo standard modificabile. **Scarta** annulla la proposta. **Esc** o **Ferma** chiudono la sessione. Le azioni hanno conseguenze reali. Il modello può sbagliare bersaglio.

Venus continua a ricevere immagini e audio anche durante la conferma. Decide ogni 500 ms. Ogni passo successivo richiede una nuova decisione del modello e la tua conferma. La proposta scade dopo 12 secondi o se parli di nuovo o cambia la schermata. Anche un’animazione può farla scadere. Sposta il pannello lontano dal bersaglio.

## Prova il flusso continuo

Apri [Autonomo · 500 ms](../mac/native-continuous.command), scegli il monitor e premi **Condividi e parla**. Il Mac invia solo il monitor scelto e l’audio del microfono. Prova in inglese. Il modello sceglie ogni mezzo secondo se intervenire, anche mentre parli. Puoi interrompere la risposta. Il profilo osserva e indica posizioni con un puntatore virtuale. Studio resta separato.

Il nuovo profilo conserva fino a tre schermate diverse nello stesso blocco. Usa una panoramica da 64 token per schermata. Per leggere testo molto piccolo puoi tornare a Live HD. Se invece selezioni **Continuo · pausa adattiva**, la Spark continua a elaborare audio e video mentre parli. Attende una pausa per rispondere una sola volta per intervento. Una pausa interna alla frase può dividere la domanda. Se due risposte sono identiche, anche senza il segnale di fine, il motore riparte da un contesto nuovo alla domanda successiva. Lo stesso accade quando interrompe un frammento ripetuto nella stessa risposta. Il pannello segnala il ripristino. Le note fissate restano sul Mac. Si perde la conversazione precedente anche se la ripetizione era corretta.

Una pausa della voce anticipa la decisione e aumenta una volta la preferenza per la risposta. Nei due profili autonomi questa preferenza è disattivata. Il profilo da 200 ms può accumulare ritardo. Vedi le [prove sul GB10](../results/continuity.md).

## Quanto è continuo il flusso di Live HD e Studio?

Il Mac continua a catturare audio e schermo durante la generazione. L'audio arriva in pacchetti consecutivi da 20 ms e l'encoder avanza ogni 100 ms. Il client invia fino a cinque immagini diverse al secondo. Ogni 500 ms il motore inserisce nel contesto al massimo un'osservazione visiva. Nella [prova dello scheduler](design.md#one-second-through-the-scheduler), un avviso comparso a 200 ms e scomparso a 400 ms è arrivato al server, ma è rimasto fuori dal contesto.

Finché rileva voce, o se manca una richiesta vocale in sospeso, il software impone l'ascolto. Una novità sullo schermo da sola non può provocare una risposta. Anche una frase rivolta a un'altra persona può interrompere la generazione. Vogliamo misurare come conservare gli eventi brevi e lasciare al modello maggiore autonomia nel decidere quando intervenire. I [risultati sul movimento](../results/flow.md) distinguono i tempi interni dall'attesa percepita.

## Motore C++ e CUDA su GB10

Il [percorso nativo](../native/README.md) esegue sulla Spark sia gli encoder sia la generazione, con memoria e gestione delle interruzioni nello stesso processo C++. Il Mac usa ancora Swift e Python. La conversione iniziale dei pesi richiede Python sulla Spark. La sessione successiva parte via SSH senza interprete sul server.

Dopo la configurazione iniziale esegui una sola volta `bash native/install.sh`. Apri [Studio nativo](../mac/native-studio.command) per provare le azioni sulla pagina fittizia o [Desktop nativo](../mac/native-live.command) per osservare uno schermo e mostrare il puntatore. Il microfono parte solo dopo il tuo consenso nell’interfaccia. Il modello lavora meglio in inglese. Le [misure e gli errori osservati](../results/runtime.md) distinguono la continuità del flusso dalla qualità delle azioni.

## Primo componente nativo su GB10

Nel [confronto CUDA](../results/native.md) abbiamo sostituito il calcolo di un blocco della rete durante la generazione di un token alla volta. Con pesi FP8 il tempo del singolo blocco è sceso del 62%, mentre il tempo totale delle 75 richieste è sceso dell'8%. La versione FP8 di PyTorch è risultata più veloce sul totale. Il codice nativo è sperimentale e rimane separato dal servizio usato nella demo.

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
