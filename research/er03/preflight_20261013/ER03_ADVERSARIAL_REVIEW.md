# ER03 — Review avversaria del preflight

Stato: GATE 1 non superato; questa review riguarda prerequisiti e protocollo, non risultati economici ER03.

| Rischio cercato | Evidenza e trattamento |
|---|---|
| Copie/same-session scambiate per OOS | Inventario fisico + session_id + SHA256. ER02F/G e Audit04 puntano allo stesso raw ER02E. Sono reference, non repliche. |
| Scarto di una sessione sfavorevole | Nessun outcome indipendente letto. Sessione INJ 6 ottobre esclusa per Q0 mancante/provenienza; mancanza ENA/BNB limita la portata ma non è da sola causa di rigetto di INJ. Regola: tutte le sessioni eleggibili per simbolo. |
| Q0 trasferito o sintetico | Qualificazione session-specific obbligatoria. Clock ER02E e clock sintetici di collaudo non sostituiscono il clock mancante della candidata. |
| Nuovi script che scrivono lo storico | Audit03/04 hard-code raw/out originali. Nessun avvio dei loro entrypoint scriventi; import read-only e nuove diagnostiche con output esclusivo isolato. Runner ER03 futuro da parametrizzare e congelare. |
| Fonte congelata non disponibile | Snapshot adapter, sette freeze file, catena dipendenze e runtime individuati e hashati; source pins e 260 file produttivi verificati. Il diverso Git HEAD non implica deriva di matching. |
| Correggere manifest per ottenere pass | Mismatch ER02D pre-fix mantenuto; originale archiviato e fix successivo verificati separatamente. Errori di risoluzione della base nel nuovo verificatore conservati e chiariti. |
| Lookahead/prezzo/seed | Test storico future-mutation e seed ricevuto entro D passano; replay campionato identico. Nessun nuovo raw processato economicamente. Replay completo futura gate3 obbligatoria. |
| Snapshot invariata e doppio consumo | Regression T1–T10 e invarianti native esistenti; confronto full/projection. Nessuna modifica a PaperBookState/PaperExchange. Nuovi input richiedono verifica completa dopo freeze. |
| Cause native vs proxy ms | Regression dimostra trade-through causativo anche con print at-price non causativo nello stesso ms. Statistiche storiche ricostruite con cause native archiviate; H3 futuro vieta proxy autorevole. |
| Tie wire inventato / L2≠FIFO | UNKNOWN primario, priorità nativa solo sensitivity; ahead L2 condizionata. Nessuna sequenza wire o posizione FIFO osservata inferita. |
| Pseudoreplicazione | Dedup e blocchi temporali, n eventi/B/draws disponibili obbligatori; non contare decisioni 200 ms come prove indipendenti. |
| IC marginali usati per differenze | Contrasti fra modelli appaiati sugli stessi blocchi; fra sessioni ricampionamento indipendente. Intersezione degli IC vietata. |
| Missing trasformato in buon risultato | Regola storica missing→0 documentata; nessun missing primario ER02E. Nuovi fill senza benchmark bloccano conferma, con quantità/count dichiarati. |
| Policy/tuning/microprice | Configurazione originale ricostruita; nessuna nuova politica. Mid futuro conservato, nessun tuning autorizzato. |
| Suite falsamente verde | Esito corrente completo da log, confrontato con nomi/traceback storico; due blocchi ambientali separati, nessuna modifica/skip ai test. |
| Markout venduto come P&L | Report e protocollo escludono accounting, inventory, fee/liquidazione. Anche stride5s resta una diagnostica controfattuale. |
| Consenso storico riusato | Receipt registry soltanto preservata; acquisizione nuova richiede autorizzazione esplicita della richiesta ER03. |

Esito della review: nessuna base per superare il data gate. Il prossimo esperimento deve acquisire evidenza temporale mancante con regola di scelta prestabilita, non selezionare una finestra dal suo outcome.
