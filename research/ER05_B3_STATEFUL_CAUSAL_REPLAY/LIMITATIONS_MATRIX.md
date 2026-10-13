# ER05-B3 — Matrice delle evidenze e delle incertezze

PASS/FAIL/NOT_EVALUABLE riguardano la prova indicata, non garanzie generiche. Non esiste un replay stateful reale in questa consegna. I test ER05-B e le regressioni eseguite restano prove sintetiche nel loro perimetro.

| Invariante o requisito | Esito ER05-B3 | Evidenza / limite |
|---|---|---|
| Hash/counts/source pins ER02E/ER03 | PASS |16 controlli di input/source, manifest originali; non autenticità anti-admin |
| Contiguità/bytes/prefix native archiviati | PASS |29 percorsi, zero mismatch; non completezza WS |
| Tre prezzi potenziali BID/ASK, coverage al D | PASS |6 serie, solo snapshot fresche; no inventory/funding |
| Disponibilità after-copy recorder | PASS delimitato | receive<=enqueue<=dequeue; enqueue dopo payload_factory nel pin |
| Availability native del dataset legacy | NOT_EVALUABLE | Non esiste bracket CausalFrame originale; modello after-copy è possibile e distinto |
| Trade identity/multiplicity venue legacy | NOT_EVALUABLE | public_trade_id null; fingerprint non prova duplicate né print distinti |
| Zero omissioni mercato/public-trade completeness | NOT_EVALUABLE | 0 verified native WS/REST non equivale a 0 missing |
| Coverage dei prezzi resting/in-flight nel programma | NOT_EVALUABLE | Nessun programma stateful reale eseguito |
| Clock/frontier/admission del nuovo programma | NOT_EVALUABLE | Q0 storiche non trasferibili; LATE/DEFER native testati su fixture |
| Un Paper/OMS, capital pooled, shared trade volume real replay | NOT_EVALUABLE | Implementazione non avviata al gate; ER05-B/regressioni separate |
| Fill-ID dedup/accounting per evento reale replay | NOT_EVALUABLE | Nessuna traccia di fill real-data prodotta |
| Reservation/funding/no short reale replay | NOT_EVALUABLE | Meccanismi sintetici verdi, non prova su eventi non eseguiti |
| KEEP/CANCEL/REPLACE/partial/in-flight real replay | NOT_EVALUABLE | Regressioni esistenti passate; nessun churn empirico ER05-B3 |
| Maker passività al D e all'arrivo | NOT_EVALUABLE | Geometria passiva al top di input; no arrival trace/cross certification |
| FIFO reale/latency/fill model calibrati | NOT_EVALUABLE | Aggregato L2, hidden/cancel davanti/impatti non osservati |
| Correttezza stateful replay completo | NOT_EVALUABLE | NON ESEGUITO, nessun PASS ricavato da schema o hash |
| P&L netto, residual mark, drawdown e lock duration | NOT_EVALUABLE | null; non zero né markout Policy A |
| Cicli cash BUY→SELL→BUY su storico | NOT_EVALUABLE | null; non conteggio di quote/crossings |
| Validità dell'inferenza economica OOS | NOT_EVALUABLE | Scopi precedenti/finestre brevi, dipendenza e selection bias |
| Freeze e file preesistenti preservati | PASS dopo verifica | results/PRESERVATION_VERIFICATION.json |

Il gate economico **non è superato**: questo non è un FAIL della strategia o un risultato P&L negativo. FAIL software richiederebbe un invariante violato in un programma eseguito; non è stato osservato in queste verifiche. UNKNOWN non viene convertito in size zero/fill certo, e NOT_EVALUABLE non viene convertito in zero occasioni/zero P&L.
