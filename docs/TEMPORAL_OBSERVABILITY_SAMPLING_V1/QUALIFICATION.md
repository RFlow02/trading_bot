# Qualificazione temporale V1

Base: `ce13cd5fac57f03e99d85dbdde33863203dab874`. Branch `feat/temporal-observability-sampling-v1`. Le fonti degli audit precedenti sono state consultate; i loro input ed evidenze non vengono riscritti. Master e gli altri worktree rimangono invariati.

- 147 test mirati PASS: 42 nuovi e 105 regressioni di runner, Targeted, observer e diagnostici precedenti.
- FULL baseline ufficiale su ce13cd5: 4.244 test, 4.241 ok + 3 skip storici, PASS, 212,68 s.
- FULL finale del candidato: 4.286 test, 4.283 ok + gli stessi 3 skip, PASS, 204,49 s. Tutte le 4.244 identità precedenti conservate, esattamente 42 aggiunte del nuovo modulo; nessun esito precedente cambiato, nuovo skip, errore di fixture o problema di identità.
- Prima FULL, precedente all'ultima autocorrezione: 4.285 test, PASS, 205,45 s; report conservato separatamente e non usato come qualifica del codice finale.
- Matrice overhead: 18 processi isolati, tre repliche SOURCE_OFF/OFF/ON per 500/200 ms, risultati nativi canonici identici per frequenza, tutte le telemetrie ON complete e zero righe perse.
- Due acquisizioni sintetiche rappresentative da 1.200/3.000 tentativi per strumento, manifest/NDJSON e readout JSON/Markdown integrali conservati con hash. Nessuna acquisizione pubblica eseguita.

Il runner FULL conserva la raccolta ufficiale, con verifica di identità. Nessun test o gate viene modificato per ottenere PASS. Ogni checkout resta fermo durante la rispettiva suite. Le misure di overhead avvengono in un momento separato dalle FULL, in processi nuovi e con stesso pacing sintetico.

## Copertura dei test

Cause individuali e simultanee, clock nulli/futuri/negativi/non finiti, limite inclusivo 2.000 ms, trade separato da flow, ready/fresh sovrapposti, warm-up già pronto non rivalutato, budget 60/150 e default 60 invariato; sleep, corpo software e deriva cumulativa distinti; writer lento, timeout, coda piena, budget, righe oversize, write parziali, crash e sessione incompleta. Il lettore rifiuta anche dati semanticamente corrotti con hash ricollegati: cause, esiti, snapshot, indici, clock e contatori devono concordare con la fonte nativa.

Prove differenziali OFF/ON su buffer/profili/Selector, ordine e contenuto callback, eccezioni native e fault dell'instrumentazione. JSON/NDJSON/manifest riproducibili con eventi, clock e writer deterministici. Le risorse realmente misurate e la coda concorrente non sono promesse come numeri identici tra run.

## Autocorrezione

1. La revisione ha aggiunto un outcome esplicito per il tentativo in cui un flusso fallisce prima della valutazione: non si perdono silenziosamente righe né si inventano ready/fresh mai eseguiti.
2. Il primo pilot grande ha esposto un problema dell'harness Windows: sostituire la classe socket impediva un controllo isinstance del Proactor, pur lasciando terminare il programma. Quel pilot non è usato per la qualifica. L'harness ora blocca connect/connect_ex/create_connection e DNS conservando il tipo socket; la matrice definitiva rifiuta stderr inatteso.
3. La pausa sintetica ogni tentativo era dominata dalla granularità delle attese Windows. Il pacing definitivo cede tempo ogni 16 giri, uguale nei modi; questa modifica appartiene solo al simulatore. Il vero observer conserva gli sleep relativi originali.
4. Il lettore iniziale controllava soprattutto la catena dei digest. La revisione ha aggiunto vincoli semantici su cause/esiti, ordinamento e indici, tempi monotonic e snapshot: ricostruire hash coerenti non basta a rendere corretta una misura.
5. Le scritture parziali e il digest reale del file vengono controllati alla chiusura. Errori dei contatori feed diventano visibili; i limiti non vengono aggirati con backpressure o righe troncate.
6. I report separano il costo di enqueue dal costo complessivo, il flow heartbeat dagli eventi trade e il numero di record dall'informazione indipendente. I valori simulati sono etichettati; CPU zero per quantizzazione non viene presentata come costo nullo.
7. La revisione durante la prima FULL ha individuato una finalizzazione tardiva: ammissioni parziali o cleanup fallito potevano essere dichiarati dopo la chiusura completa del solo writer. Ora il runner rende UNAVAILABLE la diagnostica dell'intera sessione e il lettore rifiuta acquisizioni native incomplete. Un riepilogo malformato o un errore dell'executor diagnostico non impediscono il cleanup nativo. Il nuovo test differenziale congela anche il clock dello snapshot di ammissione e verifica tutti questi casi senza cambiare gli esiti OFF/ON. Dopo la correzione è stata rieseguita la FULL finale; il report della prima rimane conservato.

## Confini e limiti

I soli percorsi preesistenti modificati sono runner pubblico, observer e hook dei contatori del client dati, oltre agli attributi dei nuovi file. Nessun cambiamento a Selector/metriche, configurazioni, E3B-4, Quote, Risk, Health, OMS, Recovery, Accounting o orchestratore. I digest dei vecchi audit si riferiscono alle loro revisioni qualificate: non vengono ricalcolati per legarli a sorgenti successivamente strumentati.

Budget 16 MiB per sidecar diagnostico; report nativo preesistente separato, non troncato. RSS dell'intero processo disponibile su Windows, altrimenti UNAVAILABLE. La nuova telemetria identifica predicati e intervalli osservati, non la causa ultima venue/rete/OS o l'indipendenza economica dei campioni. L'accettabilità live di 200 ms richiede dati nuovi e budget host dichiarati; nessun benchmark sintetico la promuove.

Commit e push sono limitati al branch secondario. Nessun merge, ordine, Paper o nuova sessione MEXC.
