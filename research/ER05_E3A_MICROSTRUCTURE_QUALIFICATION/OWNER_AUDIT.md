# ER05-E3A — audit preliminare degli owner

Svolto prima dell'implementazione e dell'analisi microstrutturale. Repository:
`C:/Users/flavi/Documents/Python/Progetti/trading_bot`, HEAD
`545678713eb6e0c3c55358cd74886eaa513bb707`.
Letto AGENTS.md: modularità, firme e reason frozen, confini Quote/OMS/Paper/Risk,
test offline e preservazione delle modifiche estranee. Nessun AGENTS.md subordinato.

Modifiche già presenti: `pair_selection/selector_files/market_universe_updated.py`,
`run_tests.py`; directory non tracciate `Claude outputs/`, `ER05_E1_live_01/`.
Non appartengono a E3A e devono restare inalterate.

| Responsabilità | Owner esistente | Uso in E3A / limite |
| --- | --- | --- |
| Bundle E2A, hash e file set | `research/ER05_E2A_TEMPORAL_ACQUISITION/capture.py:verify_bundle` | Verifica originale prima/dopo; nessun seal nuovo sull'input |
| Reader normalizzato | `replay/replay_files/raw_market_audit.py:iter_sized_raw_records`, `raw_market_models.py` | Parsing streaming schema 2, valori e contratti originali |
| Sessione e crash tail | `replay/replay_files/raw_market_recovery.py` | Contratto esaminato; nessuna recovery/riparazione del dataset |
| Recorder e banda | `validated_market_recorder.py`, `validated_market_models.py` | SIDE_TOUCH_BAND 100 bps, cap 5000, copie ACTIVE e lineage |
| Decoder di acquisizione | CCXT 4.5.78 `decode_proto_msg` | Riuso del decoder installato dopo controllo di versione e source pin |
| Decoder causale rigoroso | `mexc_d1_decoder.py:MexcD1Decoder` | Owner frozen **ETHUSDT soltanto**; nessuna estensione multisymbol implicita |
| Reducer L2 | `validated_mexc.py:ValidatedMexc.handle_delta`, `common/mexc_book_protocol.py` e bookside CCXT | Unico reducer, riapplicazione offline delle sole osservazioni; nessun Paper |
| Validità e versioni | `book_integrity.py:BookSupervisor`, `structure_reason` | Seed, first push, contiguous, overlap/backwards/gap, ACTIVE dopo due push |
| Scope e recupero | `mexc_stream_supervisor.py:MexcStreamSupervisor` | Esaminato; nessun start, socket, reseed live o chiamata REST |
| Receive clock | `mexc_feed_evidence.py:ReceiveClock`, `clock_anomalies` | Clock originali e anomalie; tolleranza diagnostica, non qualifica di drift |
| Proiezione e causalità | `causal_clock.py:ClockQualification`, `CycleClock` | Nessun nuovo clock engine o bound ricavato da percentili |
| Eventi causali per replay | `recovery/recovery_files/execution_evidence.py:captured_events` | Richiede envelope/decoded/applied/available, digest prefix e trade admission; E2A non li registra |
| Replay stateful | `research/ER05_C_ETH_STATEFUL_REPLAY/replay.py` e protocollo/addendum | Reader ETH, input/path frozen, cap 256 MiB e 200000 frame; E2A 384 MiB/533055 frame |
| Guardia inventario | Entry point pubblici `paper_closed_loop.py` + ER05-D2/D3 | Nessun opt-out pubblico; non chiamati da E3A |
| Maker only | `paper_models.py:PlaceArrivalPolicy.MAKER_ONLY_REJECT_CROSSED`, ER05-D3 | Richiesto nel futuro adattamento; nessuna modifica o esecuzione |
| Geometria | `quote_engine.py:calculate_market_geometry`, `build_side_geometry`, `quantize_price` | Solo copertura delle tre distanze reference; nessuna decisione/ordine/tuning |
| Matching resting | `paper_exchange.py` | Code UNKNOWN non diventano fill; trade-through resta un modello, FIFO reale non validato |

L'audit scalare esistente `raw_market_audit.py` non copre manifest E2A, wire range,
gate replay, simultaneità e censura. `ER05_B3/.../coverage_audit.py` usa altre
catture frozen ed esegue l'analisi all'import: non viene importato né riscritto.
È quindi necessario un modulo isolato E3A, composto dagli owner sopra.

## Limiti già identificati, prima delle metriche

- `clock_projection` e completezza feed/trade sono NOT_QUALIFIED; FIFO NOT_VALIDATED.
- I raw E2A sono precedenti al decode e non contengono l'evidenza CausalFrame D1.
- La ricezione wire e il ritorno di watch sono confini temporali distinti.
- Il recorder campiona enqueue dopo la copia del payload, prima della costruzione
  finale del record. Writer dequeue è un limite superiore conservativo di disponibilità
  del record immutabile; non è timestamp di disponibilità del decoder causale.
- I trade normalizzati possono perdere l'identità nativa; fingerprint uguali possono
  essere trade distinti. Non saranno deduplicati come eventi economici.
- L'inventario iniziale base zero vieta ASK non finanziate. Geometria ASK è soltanto
  copertura dei dati, non un ordine da inviare.

## Criteri e soglie tecniche fissati prima dell'analisi

`audit_config.json` fissa i parametri reference senza cambiarli. Freschezza book/ticker
1000 ms deriva da ER05-C; 5000 ms è la diagnostica E2A. Il margine wall/monotonic
5 ms è soltanto una diagnostica locale, mai prova della proiezione exchange.
Le classi dell'istogramma sono risoluzione descrittiva, non filtri di spread.
I cap limitano risorse di audit; il loro superamento censura, non prova un feed scorretto.
Nessuna soglia economica, ranking, fill probability, FIFO o P&L.
