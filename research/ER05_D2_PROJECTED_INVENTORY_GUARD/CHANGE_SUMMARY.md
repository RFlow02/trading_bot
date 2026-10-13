# ER05-D2 — Superfici modificate

| File | Modifica autorizzata e motivo |
|---|---|
| oms/oms_files/pre_trade_capital.py | Context e budget derivato immutabili; bound ratio/notional esatto, floor/minimi/roundtrip, proiezione e diagnosi. consume_place_budget e il DTO legacy restano semanticamente invariati |
| oms/oms_files/oms_engine.py | Guard dei READY PLACE BID finanziabili dopo diff/veto/cooldown e prima di preparazione; snapshot unico e check funding; OrderAction originale distinto da comando ridotto; risultato opzionale. Firme pubbliche OMS identiche |
| integration/integration_files/paper_decision_cycle.py | Cattura singola tupla attiva anche senza Risk; costruisce il vincolo dai totali/mark/fee/grid/limiti enabled e lo passa nel budget. Default guard True, opt-out storico esplicito keyword-only |
| integration/integration_files/risk_gate.py | Verifica pura che il context nel budget usi la stessa tupla/Accounting/mark del Risk. Firma, regole, decisioni e reason Risk invariati |
| integration/integration_files/paper_closed_loop.py | Propaga esclusivamente l'opt-out esplicito False; default True; bool validato. Nessun cambio a feedback, latch o clocks |
| research/ER05_C_ETH_STATEFUL_REPLAY/replay.py | Harness storico: False esplicito per riprodurre C/D1; flag True richiesto da D2 e sola diagnosi aggiunta al relativo output. Nessun cambiamento a PARAMS, clocks, matcher, dati o archivi |
| integration/integration_tests/test_er05d2_guard.py | Collega 12 test isolati al runner attuale mediante import della TestCase; runner/test precedenti invariati |
| research/ER05_D2_PROJECTED_INVENTORY_GUARD/ | Test, misure read-only che riusano C/D1, dossier e nuove evidenze |

L'integrazione iniziale provava nuovi parametri OMS/Risk; la revisione li ha eliminati prima della consegna usando il budget esistente. Una prova di funding preliminare è stata limitata ai soli nuovi BID protetti, preservando una chiamata al funding nei percorsi legacy/ASK. Non si pubblicano quegli approcci come implementazione finale.

I nuovi parametri Paper e il diverso argomento del builder restano estensioni frozen autorizzate dalla missione, con quattro assert precedenti falliti e conservati (due Integration, due Recovery). Non sono presentati come compatibilità piena. Nessun contratto documento/pin storico o test esistente è stato aggiornato.

Il guard non introduce owner persistenti, ledger per banda, nuove regole Risk, schema Recovery o formula Quote Engine. Selettore, Accounting, PaperExchange e tutti i dati/risultati storici rimangono identici. Le modifiche preesistenti a run_tests.py, market_universe_updated.py e il patch Claude non applicato restano fuori dal commit.
