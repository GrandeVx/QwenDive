# QwenDive sul Mac

[Progetto](../README.md) · [Installazione](setup.md#native-mac-session) · [Risultati](../results/README.md)

Abbiamo costruito un motore C++/CUDA che continua a elaborare voce e immagini mentre Venus genera una risposta sulla Spark. Il Mac acquisisce lo schermo e il microfono, mostra le risposte e gestisce le conferme. Venus riceve l’audio direttamente. Il modello interpreta la richiesta e sceglie le coordinate.

**Il limite oggi è portare a termine un compito.** Su [Spark Flow](../results/sync.md#reading-versus-acting-on-spark-flow) Venus ha letto «Approve» in modalità conversazione. Nella sessione di controllo ha risposto «Click it» senza indicare dove cliccare. In [una sessione reale](../results/sync.md#long-conversations) il motore ha continuato a ricevere audio per oltre un minuto senza produrre altro testo.

**Quanto preserviamo di Venus?** Nel [confronto di 172 secondi](../results/fidelity.md) entrambi i motori hanno riportato il dato atteso per nove domande sintetiche ripetute due volte. Il nativo ha chiuso prima 10 risposte su 18. Tutti i dati erano ancora visibili. Resta da verificare il ricordo di schermate precedenti.

## Avvio

Su un Mac già configurato apri [QwenDive](../mac/native-sync.command) o esegui `./demo.command sync`. Scegli un monitor senza dati sensibili. Quando premi **Condividi e parla**, la Spark riceve l’intero monitor e la voce. Servono i permessi Microfono e Registrazione schermo per Terminale. Parla in inglese. Le risposte sono testuali.

- **Conversazione · 1 s** è la modalità iniziale. Il motore aggiorna l’audio ogni 100 ms. Una volta al secondo Venus riceve dieci token audio e l’ultima immagine. Un menu apparso e scomparso in meno di un secondo può sfuggirgli.
- **Conversazione · 500 ms** offre decisioni più frequenti. Entrambe le modalità sono di sola lettura.
- **Controllo Mac · Sincronizzato** può proporre clic e sostituzioni di testo. Richiede Accessibilità. Controlla il punto rosa e il testo prima di confermare. **Scarta** rifiuta la proposta. **Esc** ferma il controllo.

Premi **Ferma** per cambiare profilo. La sessione successiva parte senza la memoria della precedente. **Nessuna risposta** indica che il flusso è proseguito per tre secondi senza una risposta visibile dopo la voce. **Risposta interrotta** segnala un frammento rimasto incompleto.

Senza Spark puoi aprire [Studio](../fixtures/studio/index.html) in locale. **Play demo** esegue azioni prestabilite e serve solo a verificare l’interfaccia.
