# ER05-A — Piano di qualificazione offline dei meccanismi attuali

**Piano da approvare, non test implementati/eseguiti in ER05-A.** Policy v1 mid/spread invariata; niente KAMA, microprice, tuning di bandwidth/inventory/Selector o acquisizioni live. Un unico OrderStore/PaperExchange per simbolo, owner seriale, capitale reale della fixture non replicato per ogni banda. I test esistenti rimangono integri.

## Scenari e criteri

| ID | Scenario deterministico / avversariale | Osservabile obbligatorio |
|---|---|---|
| T01 | Sola USDT iniziale, tre livelli BID con ASK capacity = 0 | Pesi/target riconciliati; nessuna SELL non coperta; fee comprese; bilanci non negativi |
| T02 | BUY partial → nuovo snapshot → ASK → SELL partial → nuovi BID | Carry reale di Accounting/fill IDs; crypto e cash riciclati; nessun dato virtuale Pine |
| T03 | Tutte le bande contemporanee, print abbastanza grande da colpire più prezzi | Quantità totale dei fill ≤ print, priorità simulata documentata, capitale condiviso |
| T04 | N = 1/3/10, decay = 1 e decay < 1 | Ripartizione normalizzata e monotona secondo config, scarti minimi senza riallocazione implicita |
| T05 | Più livelli collassano allo stesso tick o quantità sotto minimo | Numero effettivo esplicito, quote/quantity valide, nessun doppio ordine al prezzo, dust residua |
| T06 | BUY partial a prezzo invariato con remaining≤desired≤original | KEEP secondo covered_after_fills, stesso client ID/arrivo, nessun refill automatico |
| T07 | Desired sopra original o sotto remaining, anche dopo nuovi BUY/SELL | Ridimensionamento/replace corretto, nessuna esposizione eccedente, residui contabilizzati |
| T08 | CANCEL richiesto, fill prima di cancel effective, confirm/reject/ack tardivi | Fill applicato una volta; quote/base riservati fino a terminale; nuovo PLACE non usa capitale in flight |
| T09 | Più cambi di mid/spread durante un replace | Usare ultimo desired dopo conferma; nessun prezzo vecchio rimesso dal piano precedente |
| T10 | Fill prima di ack e risposta fill duplicata | Accettazione da evidenza fill, ack successiva no-op, stock/cash/P&L invariati al duplicato |
| T11 | SELL passiva sotto average_cost, poi zero stock | Perdita realizzata corretta con fee; cost basis si azzera solo a base = 0; nessun profit floor inventato |
| T12 | Inventory ratio agli estremi, target ASK ridotto, dust e iniziale stock non nullo | Applicazione delle regole esplicite; inventario trattenuto visibile, non perdita di dati |
| T13 | Saldo libero basso per riserve KEEP/PENDING_NEW/cancel-pending | Totale/capacità/disponibile distinti, niente oscillazione self-cancel o doppia sottrazione |
| T14 | Ladder che porta count/notional proiettati oltre limite dopo un singolo batch | Separare letture Risk active/proposed; il test deve esporre l'eventuale overshoot, non cambiare i Reading per passare |
| T15 | Ordine valido al D ma crossed all'arrivo dopo latenza | Segnalare incompatibilità col mandato maker; Paper acceptance UNKNOWN non diventa fill reale/venue reject certificato |
| T16 | Nuova ASK incrocia vecchio BID cancel-pending; due bande finiscono allo stesso prezzo | Conservare conflitto visibile; non dedurre sicurezza dal solo nuovo desired set |
| T17 | Prezzi oscillano di un tick, spread/qty cambiano ripetutamente | Conteggi KEEP/CANCEL/PLACE, durata ordini, queue reset; nessuna perdita sistematica dichiarata senza evidenza |
| T18 | Book invalido/stale, prezzi off-grid, heartbeat/gap, Q0 scaduto, clock locale regressivo | Fail closed/Health/Risk secondo contratti; no fill di UNKNOWN inventato, zero lookahead |
| T19 | Health veto, loss/drawdown, kill e hard-stop latch | Risk una volta, cancel/pull corretti, niente override strategico per vendere al costo o evitare loss |
| T20 | Eccezione dopo preparazione OMS, dopo primo route o metà feedback; interrupt | Fail-stop senza rollback/retry opportunistico; quarantena e riconciliazione, effetti parziali preservati |
| T21 | Mercato non più eleggibile con BUY pending, ASK partial e crypto residua | Stop ingressi/cancel policy esplicita; ordini = 0 non implica stock = 0; residui non spostati come USDT |
| T22 | Due simboli condividono gli stessi 100 USDT, entrambi desiderano 80 | Qualificazione portfolio deve rifiutare 160 finanziati; budget per simbolo non è sufficiente |
| T23 | Checkpoint, restore logico, tail incompleto e retry fill | Accounting/fill IDs riconciliati, no resume della coda Paper, nessun owner/schema ignoto inserito |
| T24 | Mutazione di mercato/eventi dopo D e oltre frontiera già processata | Quote/input di D immutati; solo esiti/benchmark futuri possono cambiare, errore su backdating |

T01–T13 e T18–T20/T23–T24 qualificano principalmente responsabilità esistenti. T14–T17/T21–T22 sono falsificatori dei limiti o gap: possono produrre una conclusione negativa utile. Non è legittimo chiamare PASS una garanzia che il modello non rappresenta.

## Regressioni esistenti da riusare nella fase autorizzata

- Quote Engine: `test_quote_engine.py`, `test_inventory.py`, `test_sizing.py`, `test_volatility.py`.
- OMS/Accounting: `test_diff_engine.py`, `test_action_planner.py`, `test_order_normalizer.py`, `test_order_state_machine.py`, `test_execution_handler.py`, `test_pre_trade_capital.py`; `test_balance_engine.py`, `test_accouting_engine.py`, `test_accounting_pnl.py`.
- Integration: `test_capital_cycle_snapshot.py`, `test_risk_capital_snapshot.py`, `test_quote_inventory_bridge.py`, `test_paper_decision_cycle.py`, `test_paper_closed_loop.py`, `test_risk_paper_closed_loop.py`, `test_execution_boundary_acceptance.py`.
- Paper: partial/queue/cancel e `test_oms_paper_full_loop.py`, `test_paper_boundary_interrupts.py`; scenari di volumi condivisi e duplicati al prezzo.
- Recovery: `test_state_bridge.py`, `test_prepared_batch_journal.py`, `test_feedback_batch_journal.py`, `test_paper_reconciliation.py`, `test_session_continuity.py`, `test_supervised_trial.py`.

I nomi elencati sono presenti nel working tree esaminato. Dopo modifiche approvate usare il runtime pinned con `-B -s`, eseguire la suite pertinente e il runner completo richiesto da AGENTS, preservando i test live opt-in. Distinguere gli 8 problemi Research storici da nuove regressioni, confrontando nomi/traceback; nessun skip o indebolimento degli assert per ottenere verde.

## Replay e report economico eventuali

Una fixture OHLCV non è un feed di fill. Se verrà autorizzato un replay, price geometry, ordini aperti, volumi trade, latenza, cancel e Accounting devono evolvere nello stesso runtime e rispettare la disponibilità dei dati a D. Preservare gli adapter/contratti frozen; dichiarare limiti di band coverage e matching.

Confrontare intere tracce e stato finale, non soltanto somme fill/P&L. Riportare quote/KEEP/replace/reject, maker-invalid, partial, tempo/volume UNKNOWN, capitale impegnato, inventario/dust finale e fee. Non sommare decisioni a 200 ms indipendenti come programma eseguibile. Un futuro studio statistico richiede protocollo proprio, split temporale e dipendenza dei campioni dichiarata; nessun threshold viene scelto sui P&L ER03/ER04.
