# Discovery Gate v1 — Empirical Evidence Audit v1

Audit offline del 2026-10-08. Campagna: `mexc_spot_discovery_20261006_v1`.

## 1. Scopo e risultato

L’audit descrive i segni dei veri campioni `post_fill_move_1s_bps` e `post_fill_move_5s_bps` del proxy R2 e distingue i vincoli A–G. Non misura fill reali, P&L, edge o qualità di esecuzione Paper; non è un backtest e non avvia una campagna.

Le **12 finestre della review sono confermate come 9 finestre simbolo di calibrazione + 3 di DISCOVERY**, appartenenti a quattro sessioni raw, non a dodici catture indipendenti. Il registry contiene anche tre finestre DISCOVERY successive: sono riportate separatamente come evidenza aggiuntiva, per un inventario totale di **15 finestre simbolo / 5 sessioni valide**. Un run annullato e un’acquisizione fallita sono esclusi.

Nelle tre finestre pulite originarie i risultati ufficiali sono due `FAIL` e un `NOT_EVALUABLE`, quindi zero candidati: 龙虾 viola C, D ed E; LYN viola D in due celle; MOVR ha campioni insufficienti e conserva violazioni C/D. Nelle tre finestre successive tutti i risultati sono `NOT_EVALUABLE` per il floor dei campioni; altre violazioni restano visibili. Il rapporto di D può essere attenuato dagli zeri senza che il gate completo passi.

I journal originali permettono la riconciliazione esatta di **24 celle** pulite. Le calibrazioni non hanno report R2 originali associati: ulteriori **36 celle** sono ottenute con una rielaborazione offline autorizzata dei raw, usando il codice e il contratto congelati. Quelle diagnosi sono retrospettive e non diventano esiti ufficiali o conferme indipendenti.

## 2. Repository, baseline e protezioni

- HEAD iniziale verificato: `01e2e02cb9fd9fdb63b1fcd6cd06d1f26cb85191`; branch `master`; Python `3.14.7`.
- Baseline effettiva: `python -B run_tests.py` → **2683/2683**, `OK` (158.583 s).
- Modifiche locali iniziali, non staged: `run_tests.py` e `pair_selection/selector_files/market_universe_updated.py`; index iniziale vuoto. Entrambe preservate byte per byte e lasciate non staged.
- Prima dell’analisi sono stati inventariati e sottoposti a SHA-256 366 file tracked e 135 file runtime sotto `research/outputs` / `research/state`. Il controllo finale verifica gli stessi byte e gli stessi nomi, inclusi i file ignorati.
- Vengono aggiunti soltanto questo documento, `research/research_files/discovery_empirical_audit.py` e `research/research_tests/test_discovery_empirical_audit.py`. Nessun file esistente è modificato dall’audit.

## 3. Inventory e provenance

Il path predefinito `research/state/exploration_registry.jsonl` è `NOT_AVAILABLE`. Il registro effettivamente presente della campagna è `research/outputs/mexc_spot_discovery_20261006_v1/state/exploration_registry.jsonl`: **40 eventi**; lo stato viene letto tramite `Registry.load()` / `campaign()`, senza append o riparazioni. I **88 riferimenti a fonti** negli eventi hanno SHA-256 dichiarati corrispondenti ai byte disponibili. Riferimenti ripetuti non sono catture aggiuntive.

Tutti i cinque raw validi passano il parser schema 2 pubblico `quote_distance_fill_proxy.load_capture`: `COMPLETE`, `FAIL_STOP`, header/footer, identità, lineage e conteggi reconciliati con il summary. L’identità `session_id/window_id/start/end` coincide con il registry per tutte le 15 finestre. Le fonti legacy R1/V1 e i benchmark sintetici nei checkpoint locali sono riconosciuti come tali e non sostituiscono R2.

| Window | Symbol | Cohort | Raw / Summary | R2 originale | Journal originale | Gate registrato | Provenance |
| --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | CT/USDT | CALIBRATION | VALIDATED / VERIFIED | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE; calibration excluded | Summary verificato; raw VERIFIED |
| W02 | CRV/USDT | CALIBRATION | VALIDATED / VERIFIED | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE; calibration excluded | Summary verificato; raw VERIFIED |
| W03 | ZRO/USDT | CALIBRATION | VALIDATED / VERIFIED | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE; calibration excluded | Summary verificato; raw VERIFIED |
| W04 | ZRO/USDT | CALIBRATION | VALIDATED / VERIFIED | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE; calibration excluded | Summary verificato; raw VERIFIED |
| W05 | DOT/USDT | CALIBRATION | VALIDATED / VERIFIED | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE; calibration excluded | Summary verificato; raw VERIFIED |
| W06 | INJ/USDT | CALIBRATION | VALIDATED / VERIFIED | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE; calibration excluded | Summary verificato; raw VERIFIED |
| W07 | DOT/USDT | CALIBRATION | VALIDATED / VERIFIED | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE; calibration excluded | Summary verificato; raw HASH_RECORDED_NO_DECLARATION |
| W08 | NMR/USDT | CALIBRATION | VALIDATED / VERIFIED | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE; calibration excluded | Summary verificato; raw HASH_RECORDED_NO_DECLARATION |
| W09 | ASTER/USDT | CALIBRATION | VALIDATED / VERIFIED | NOT_AVAILABLE | NOT_AVAILABLE | NOT_AVAILABLE; calibration excluded | Summary verificato; raw HASH_RECORDED_NO_DECLARATION |
| W10 | 龙虾/USDT | CLEAN_TEST | VALIDATED / VERIFIED | VERIFIED | VERIFIED | FAIL | verificata sui path dichiarati |
| W11 | MOVR/USDT | CLEAN_TEST | VALIDATED / VERIFIED | VERIFIED | VERIFIED | NOT_EVALUABLE | verificata sui path dichiarati |
| W12 | LYN/USDT | CLEAN_TEST | VALIDATED / VERIFIED | VERIFIED | VERIFIED | FAIL | verificata sui path dichiarati |
| W13 | USELESS/USDT | CLEAN_TEST | VALIDATED / VERIFIED | VERIFIED | HASH_VERIFIED_PATH_VARIANT | NOT_EVALUABLE | contenuto verificato; path journal divergente |
| W14 | MBG/USDT | CLEAN_TEST | VALIDATED / VERIFIED | VERIFIED | HASH_VERIFIED_PATH_VARIANT | NOT_EVALUABLE | contenuto verificato; path journal divergente |
| W15 | SAND/USDT | CLEAN_TEST | VALIDATED / VERIFIED | VERIFIED | HASH_VERIFIED_PATH_VARIANT | NOT_EVALUABLE | contenuto verificato; path journal divergente |

Conteggi del manifest (categorie esplicitamente distinte, non da sommare):

| Categoria | 12 originarie | 3 successive | Totale 15 |
| --- | --- | --- | --- |
| R2/journal originali e path letterali completamente verificati | 3 | 0 | 3 |
| R2 originale verificato + journal con SHA esatto ma path dichiarato assente | 0 | 3 | 3 |
| Verificabili solo tramite aggregati, senza osservazioni accessibili | 0 | 0 | 0 |
| Prive di raw validato | 0 | 0 | 0 |
| Prive di journal R2 originale | 9 | 0 | 9 |
| Report R2 storico originale NOT_RECONSTRUCTABLE / non disponibile | 9 | 0 | 9 |
| Post-fill della cella congelata non ricostruibili dopo replay autorizzato | 0 | 0 | 0 |
| Escluse per hash errato o identità invalida tra le 15 | 0 | 0 | 0 |

Le nove calibrazioni rimangono incomplete come **evidenza R2 storica originale**, anche dopo il replay. I nuovi journal del replay sono artefatti temporanei dell’audit, non journal originali ritrovati. Le tre finestre successive non vengono incluse nel conteggio “path letterali completamente verificati”.

### 3.1 Sessioni e intervalli

| Session / window_id | Finestre | Cohort | Capture start UTC | Capture end UTC |
| --- | --- | --- | --- | --- |
| `13b854ad59b141bfa7bab89f70968f96` | W01, W02, W03 | CALIBRATION | 2026-10-06T09:02:18.477000Z | 2026-10-06T09:17:34.689000Z |
| `0069d3aa593746deae86b29a2ba06ee8` | W04, W05, W06 | CALIBRATION | 2026-10-06T12:06:22.230000Z | 2026-10-06T12:36:41.375000Z |
| `c81e30571b5c4e3c9894876d958536c9` | W07, W08, W09 | CALIBRATION | 2026-10-06T16:34:34.348000Z | 2026-10-06T17:04:49.140000Z |
| `117daa1e0caa49359d5e30156dfefd0b` | W10, W11, W12 | CLEAN_TEST | 2026-10-07T06:55:35.876000Z | 2026-10-07T07:25:51.142000Z |
| `9c906e551d55426689c64bc415ca1d01` | W13, W14, W15 | CLEAN_TEST | 2026-10-07T10:41:53.047000Z | 2026-10-07T11:12:21.148000Z |

`window_id` coincide con `session_id` negli eventi effettivi; l’identità di una finestra simbolo include anche `campaign_id` e `symbol`. Gli ID W01–W15 sono etichette dell’audit, non nuovi ID di registry.

| Window | Linea registry | Event ID | Mode | Batch ID | Result / status ufficiale |
| --- | --- | --- | --- | --- | --- |
| W01 | 2 | `0c5b0004e0f9e574a2b79b97f1522502bc254327811794d704ab1f65dbc7d85a` | CALIBRATION | NOT_AVAILABLE | EXCLUDED_FROM_CAMPAIGN_TESTS / PRE_CAMPAIGN_CALIBRATION |
| W02 | 3 | `4238f14124d894adea66b62280149dfe720c2bd365fb99c6e4168ce9e298d47a` | CALIBRATION | NOT_AVAILABLE | EXCLUDED_FROM_CAMPAIGN_TESTS / PRE_CAMPAIGN_CALIBRATION |
| W03 | 4 | `f80f7c02bbf5b86a55277eb3cf9143a26361e9cba8ec616cccc0e26c486d8608` | CALIBRATION | NOT_AVAILABLE | EXCLUDED_FROM_CAMPAIGN_TESTS / PRE_CAMPAIGN_CALIBRATION |
| W04 | 5 | `298f9fb9784c21a5b53703263ad832eec8c8d7f566dc524e3b5b159161765230` | CALIBRATION | NOT_AVAILABLE | EXCLUDED_FROM_CAMPAIGN_TESTS / PRE_CAMPAIGN_CALIBRATION |
| W05 | 6 | `9626b83ab3f5ca186a74c44e9e3c9e1dbbd5cfa5373d0a7323580828fd822075` | CALIBRATION | NOT_AVAILABLE | EXCLUDED_FROM_CAMPAIGN_TESTS / PRE_CAMPAIGN_CALIBRATION |
| W06 | 7 | `d2405b4666062922b9eaf525303ae4902a2818173fe9820092db5e1c4918b539` | CALIBRATION | NOT_AVAILABLE | EXCLUDED_FROM_CAMPAIGN_TESTS / PRE_CAMPAIGN_CALIBRATION |
| W07 | 8 | `7f0375224c416c19d1816fa95111c3b3a671efd35677825fd02e3f613bafc617` | CALIBRATION | NOT_AVAILABLE | EXCLUDED_FROM_CAMPAIGN_TESTS / PRE_CAMPAIGN_CALIBRATION |
| W08 | 9 | `de787fd57127621931644496ecf091d86e19fb3495f3a1db9df1050fd71f54fa` | CALIBRATION | NOT_AVAILABLE | EXCLUDED_FROM_CAMPAIGN_TESTS / PRE_CAMPAIGN_CALIBRATION |
| W09 | 10 | `027191f1c22325d1ffe531530642a57b28f13877e693deb3a2eb42874566da22` | CALIBRATION | NOT_AVAILABLE | EXCLUDED_FROM_CAMPAIGN_TESTS / PRE_CAMPAIGN_CALIBRATION |
| W10 | 18 | `7fa3d02b9ebc83d808e7b553844ded36694860213cb02d2f893cd69637d349b0` | DISCOVERY | `29276e326f500fde518d4d99add7f48a6f688c12a96c9299b8aaf26b8b107ec6` | FAIL / DISCOVERY_FAILED |
| W11 | 22 | `7e559b9016c0cc5bc5a100b18295cdb23a3e0c28d32ae64d30cd5e616105dc24` | DISCOVERY | `29276e326f500fde518d4d99add7f48a6f688c12a96c9299b8aaf26b8b107ec6` | NOT_EVALUABLE / DISCOVERY_NOT_EVALUABLE |
| W12 | 26 | `2a7549601b8475e0cfbba04db0e7472694cf5373d43da9dae3c9336edb62ddef` | DISCOVERY | `29276e326f500fde518d4d99add7f48a6f688c12a96c9299b8aaf26b8b107ec6` | FAIL / DISCOVERY_FAILED |
| W13 | 31 | `04eb51235b01050fe658ee7c6d2aecfb4035b6b97604c37e33bb33b0e5a8a5fe` | DISCOVERY | `00e9da5c53093eaaa717ac6061b9cbe25b6f0449c464d886b09fd69351130f1e` | NOT_EVALUABLE / DISCOVERY_NOT_EVALUABLE |
| W14 | 35 | `f215c9977f007435019c8e2b5abae68883146d5163507348e41971217b507ed4` | DISCOVERY | `00e9da5c53093eaaa717ac6061b9cbe25b6f0449c464d886b09fd69351130f1e` | NOT_EVALUABLE / DISCOVERY_NOT_EVALUABLE |
| W15 | 39 | `910a9eda411f31c3214170460c386f0c1f5e310d8c37e16865c08053b4b3185c` | DISCOVERY | `00e9da5c53093eaaa717ac6061b9cbe25b6f0449c464d886b09fd69351130f1e` | NOT_EVALUABLE / DISCOVERY_NOT_EVALUABLE |

Per W01–W09: `model_version=CONTROLLED_DISCOVERY_MANAGER_V1`, `git_commit=null`, nessuna versione di gate valutato, nessun batch, motivo `GATE_DESIGNED_AFTER_OBSERVATION`; `PRE_CAMPAIGN_CALIBRATION` non equivale a un FAIL del gate. Il freeze della campagna, registrato all’evento iniziale, porta Git `42c3e1d3beadb40dbeb4529ac92dd2ae64ec8ce5`.

Per W10–W12: `model_version=CONTROLLED_DISCOVERY_MANAGER_V1`, Git dell’evento `b08d5da46a77fd27645ebc9d759e051ba254a44f`, analizzatore originale `QUOTE_DISTANCE_FILL_PROXY_V2_R2`, gate effettivamente valutato `DISCOVERY_GATE_V1`. Il piano `230d8a56d17ddfc6f8af9c3db50cd0234d4d8f6ca76299789984ad998347c617` è registrato a `2026-10-07T06:51:42.495123Z`, prima della cattura; i simboli coincidono con il batch selezionato. Non ci sono finestre CONFIRMATION in questo inventario.

Per W13–W15: `model_version=CONTROLLED_DISCOVERY_MANAGER_V1`, Git dell’evento `bd6fc343f944d38eb2edfb8e1bbb9a22b4c2ebb2`, analizzatore originale `QUOTE_DISTANCE_FILL_PROXY_V2_R2`, gate effettivamente valutato `DISCOVERY_GATE_V1`. Il piano `5fef1caf9474ea80a74fb78161717cf70a9512ce7a023e9c5aa540c81d758918` è registrato a `2026-10-07T10:41:52.386849Z`, prima della cattura; i simboli coincidono con il batch selezionato. Non ci sono finestre CONFIRMATION in questo inventario.

Gli eventi non contengono un campo `gate_version` separato: `model_version` identifica il manager. La versione del gate è verificata dalla configurazione persistita della campagna e dal codice `discovery_gate.py` ai Git degli eventi, identico a HEAD per entrambi i gruppi. Non si confonde la versione del manager con quella dell’analizzatore o del gate.

### 3.2 Esclusioni effettive

- Linea 12, `RUN_VOIDED`, evento `35018770c16a9e3bc66fe7f5070a03d4b11d62b4524ed39ffeae2b57f4bec01e`: `OBSERVED_BEFORE_PLAN`; intervallo `2026-10-06T20:58:35.973558Z` → `2026-10-06T21:14:27.072416Z`; sessione `NOT_AVAILABLE`. Non entra nelle 15 finestre né nei denominatori puliti.
- Linea 14, `ACQUISITION_FAILED`, evento `f4fd9a5082cb5862abed51bf9386822d06f37847dc069be7dc45c43b864f5f03`: `STARTUP_INTEGRITY_TIMEOUT`; intervallo `2026-10-07T06:02:37.350000Z` → `2026-10-07T06:04:10.837000Z`; sessione `93fd5281f5574263877052df2943c1e4`. Non entra nelle 15 finestre né nei denominatori puliti.

Il run annullato espone BTW/US/FOXSY/ORCA/CRV prima del piano e non fornisce un’identità di sessione da inventare. L’acquisizione fallita riguarda il tentativo 龙虾/CASHCAT/ZANO: ZANO fallisce lo startup; summary `CAPTURE_ERROR`, motivo `STARTUP_INTEGRITY_TIMEOUT`, finestra di ricezione utile dichiarata zero. L’eventuale presenza di record raw non la rende una finestra valida. I checkpoint e il clone di profiling R2 del primo clean run non sono nuove osservazioni.

### 3.3 Discrepanza del journal successivo

Il report successivo dichiara `research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/r2.partial/r2.ledger.jsonl`, che è **NOT_AVAILABLE**. Il file pubblicato esistente `research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/r2/r2.ledger.jsonl` ha esattamente il SHA-256 dichiarato `e3e2b45f0ff52a581ce710883660583d9736325f96ca20c3eb31cd1b734181be` e i conteggi di righe/fill dichiarati. Il controllo del path pubblicato è una verifica separata e viene marcato `HASH_VERIFIED_PATH_VARIANT`: nessun percorso nel report, hash o file è stato corretto, spostato o riscritto. Le osservazioni sono utilizzate per il contenuto verificato, mantenendo il limite di provenance del path letterale.

## 4. Metodo e semantica degli zeri

La sola cella selezionata è `CONTINUOUS`, `distance_bps=3`, `rearm_delay_ms=500`, `requote_latency_ms=250`, budget per scenario `30` USDT, notional `10`, nessun tick fornito. Le altre celle del grid non sono alternative o campioni da aggregare. La selezione richiede una e una sola corrispondenza esatta.

`negative_ratio()` conta strettamente `value < 0` e divide per `len(values)`: zero e `-0.0` sono inclusi nel denominatore ma non nel numeratore (`pair_selection/selector_files/pair_metrics_updated.py:890–898`). Il helper non filtra da solo i non finiti. Nel percorso R2 i post-fill mancanti (`None`) vengono esclusi per orizzonte e lato; il denominatore autorevole `sides[side].ALL.valid_post_fill_move_{horizon}s_samples` è costruito da R1 (`quote_distance_fill_proxy_v2_r1.py:453–456`) e i non finiti sono rifiutati da `distribution()` (`quote_distance_fill_proxy.py:286–291`). Le distribuzioni R2 per evidence class hanno la stessa definizione (`quote_distance_fill_proxy_v2_r2.py:422–428`).

Il movimento è `gross_markout - entry_edge` (`pair_metrics_updated.py:861–870`), secondo il segno del lato. Il book futuro è cercato dopo 1s/5s, con tolleranza temporale 250 ms, indice causale e stessa generation/lineage; in assenza di evidenza coerente il valore è `None` (`quote_distance_fill_proxy.py:472–492`, chiamato da R2 a riga 541). Non è una generica differenza fra due mid. Gli zeri sono esattamente quelli serializzati da quel calcolo float, senza epsilon o soglia di tick.

Le righe FILL originali sono lette sequenzialmente con JSON stretto e filtrate per simbolo/cella. Si verificano schema dei campi, lato, budget, SHA del journal, conteggio totale righe/fill e fill di riferimento per lato. `n_missing_or_invalid` è il numero di righe FILL selezionate con movimento mancante/non valido per quell’orizzonte, non il numero di raw book scartati; non si inventano righe per campi assenti. Nei journal utilizzati non ci sono non finiti: gli assenti sono `null`.

Per ogni cella:

```text
n_valid = n_negative + n_zero + n_positive
n_nonzero = n_negative + n_positive
p_negative = n_negative / n_valid
z = n_zero / n_valid
p_positive = n_positive / n_valid
q = n_negative / n_nonzero, se n_nonzero > 0; altrimenti NOT_EVALUABLE
p_negative = (1-z) * q, quando q è definito
```

Le identità sono verificate per tutte le 60 celle; `p_negative=(1-z)q` entro precisione float (tolleranza rappresentativa 3e-16, non applicata ai segni). La riconciliazione con R2 usa conteggi interi esatti e rapporti entro due ULP; nessun mismatch. Le percentuali in tabella sono arrotondate a quattro decimali soltanto per la lettura; decisioni e confronti usano i valori originali completi.

### 4.1 Ricostruzione originale e replay isolato

Per W10–W15: 24/24 conteggi validi, rapporti negativi e fill totali per lato coincidono con **R2 originale**. Gli zeri sono contati dalle osservazioni dei journal, mai invertendo un rapporto aggregato. Result, reason codes e tutte le metriche confrontate coincidono con i sei eventi originali del registry; versione del gate e configurazione persistita coincidono con `GATE_CONFIG`.

Per W01–W09 non esiste un report R2 originale da confrontare: quel confronto rimane `NOT_AVAILABLE`. È stata eseguita una rielaborazione offline con le API pubbliche `R2.load_capture()` e `R2.analyze_events_to_outputs(..., journal_mode="fills")`. Si usa l’intero grid congelato (300 scenari per capture di tre simboli), poi si estrae solo la reference cell. Nessun helper privato è importato dall’audit. Ogni capture è elaborata separatamente; il parser pubblico conserva soltanto la proiezione necessaria, il journal è letto sequenzialmente. Non viene pubblicato niente in `research/outputs`.

Gli output nuovi sono isolati sotto `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1`; tre subdirectory identificate dai session ID, ciascuna con `audit_r2.json`, `audit_r2.md`, `audit_r2.ledger.jsonl`, più `manifest.json`. I file sono **audit-only**, non evidenza di campagna. Per ciascun replay SHA raw/summary restano quelli originali, config/cella/capitale sono quelli congelati e 36/36 conteggi/rapporti coincidono con il report del medesimo replay; questo controllo non è spacciato per una concordanza con un R2 storico assente.

Prima del replay i byte Git dei seguenti moduli a HEAD sono stati confrontati con il commit del freeze della campagna `42c3e1d3beadb40dbeb4529ac92dd2ae64ec8ce5`, ottenendo identità esatta. Anche il testo dei file di lavoro coincide; CRLF/LF è normalizzato per questo solo confronto del testo.

| Modulo | SHA-256 byte Git identici al freeze |
| --- | --- |
| pair_selection/selector_files/pair_metrics_updated.py | `b2afe164a8d1aec18cb0de802c91e9d041a80c7805abd283e30cfa77f82b272f` |
| research/research_files/quote_distance_fill_proxy.py | `9d374f585f92a5b828d09da9b22fb8372a0414badcec8272f7d4b82cbf038e38` |
| research/research_files/quote_distance_fill_proxy_v2.py | `3dc5f96289ce55aa832c5fa742ba869e32954ca08770fb4afde6804aa839f4c9` |
| research/research_files/quote_distance_fill_proxy_v2_r1.py | `76af75355521e5867fa4a5527562dcb5f2671a74a56b0425d67a25e794d290ca` |
| research/research_files/quote_distance_fill_proxy_v2_r2.py | `0e05ccc96ec5d6224e7ba2cd5a901dfd336ab90379578299f86413059ccc8de0` |

La configurazione R2 storica di una calibrazione non viene inventata: il budget 30 e il grid del replay appartengono al **contratto della campagna congelato**, applicato retrospettivamente. La mancanza del report storico e del suo Git resta documentata. Le diagnosi così ottenute non sostituiscono lo stato `EXCLUDED_FROM_CAMPAIGN_TESTS`.

## 5. Contratto A–G e precedenza

Tutte le diagnosi chiamano l’evaluatore pubblico `evaluate_gate()`; nessuna policy parallela. Il gate persistito della campagna è esattamente `DISCOVERY_GATE_V1`; le soglie qui trascritte sono lette dalla configurazione verificata, non usate come nuove regole.

| Criterio | Condizione congelata |
| --- | --- |
| A | Raw valido, provenance verificata, report R2, capitale/config coerenti; capitale reference = 30 USDT. |
| B | Almeno 10 campioni validi per ogni lato/orizzonte; almeno 25 min di observation_monotonic_ms per simbolo. |
| C | Mediana per cella >= -tolerance_bps; tolerance = min(spread_p50_bps / 4, 3). |
| D | negative_post_fill_move ratio <= 0.5; solo > soglia fallisce, uguaglianza passa. |
| E | touch_supported_fill_ratio >= 0.25, separatamente BID e ASK. |
| F | ask_released_base / bid_acquired_base >= 0.25; acquisito zero/mancante → NOT_EVALUABLE. |
| G | bid_blocked_observation_fraction <= 0.75. |

Il median spread C è quello R2, time-weighted sui book validi con max gap 1s e clock receive-wall; non è lo spread del prescreen (`R2:608–618`, `discovery_gate.py:142–151`). Il criterio D fallisce solo se il rapporto è **strettamente maggiore** della soglia (`discovery_gate.py:163–166`). `NOT_EVALUABLE` prevale su `FAIL` nel risultato finale (`discovery_gate.py:176–178`); nella diagnosi si conservano le violazioni di altri criteri. A=`PASS` nel replay significa che i suoi input sono validati, non che è stato ritrovato un report storico.

## 6. A — Finestre di calibrazione: analisi retrospettiva

W01–W09 sono soltanto calibrazioni. Le seguenti misure derivano da raw autentici rielaborati offline con il contratto congelato; **nessuna valutazione GATE_EVALUATED storica** è disponibile. I risultati della colonna finale sono controfattuali descrittivi, non promozioni di mercato.

| Window | Symbol | A | B | C | D | E | F | G | Outcome audit retrospettivo |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | CT/USDT | PASS | NOT_EVALUABLE | PASS | FAIL | FAIL | PASS | PASS | NOT_EVALUABLE |
| W02 | CRV/USDT | PASS | NOT_EVALUABLE | PASS | PASS | FAIL | PASS | PASS | NOT_EVALUABLE |
| W03 | ZRO/USDT | PASS | NOT_EVALUABLE | PASS | PASS | FAIL | PASS | PASS | NOT_EVALUABLE |
| W04 | ZRO/USDT | PASS | PASS | PASS | FAIL | FAIL | PASS | PASS | FAIL |
| W05 | DOT/USDT | PASS | NOT_EVALUABLE | FAIL | FAIL | PASS | PASS | FAIL | NOT_EVALUABLE |
| W06 | INJ/USDT | PASS | PASS | PASS | FAIL | PASS | PASS | PASS | FAIL |
| W07 | DOT/USDT | PASS | NOT_EVALUABLE | PASS | PASS | PASS | PASS | FAIL | NOT_EVALUABLE |
| W08 | NMR/USDT | PASS | PASS | FAIL | FAIL | PASS | PASS | PASS | FAIL |
| W09 | ASTER/USDT | PASS | NOT_EVALUABLE | FAIL | FAIL | PASS | PASS | PASS | NOT_EVALUABLE |

### 6.1 Segni, z e q — replay

| W | Cella | Neg | Zero | Pos | Valid | Missing | Nonzero | p_negative | z | p_positive | q | D replay |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | BID:1s | 23 | 28 | 13 | 64 | 2 | 36 | 35.9375% | 43.7500% | 20.3125% | 63.8889% | PASS |
| W01 | BID:5s | 29 | 8 | 17 | 54 | 12 | 46 | 53.7037% | 14.8148% | 31.4815% | 63.0435% | FAIL |
| W01 | ASK:1s | 23 | 16 | 12 | 51 | 9 | 35 | 45.0980% | 31.3725% | 23.5294% | 65.7143% | PASS |
| W01 | ASK:5s | 27 | 6 | 18 | 51 | 9 | 45 | 52.9412% | 11.7647% | 35.2941% | 60.0000% | FAIL |
| W02 | BID:1s | 0 | 6 | 0 | 6 | 2 | 0 | 0.0000% | 100.0000% | 0.0000% | NOT_EVALUABLE | PASS |
| W02 | BID:5s | 0 | 2 | 2 | 4 | 4 | 2 | 0.0000% | 50.0000% | 50.0000% | 0.0000% | PASS |
| W02 | ASK:1s | 1 | 3 | 0 | 4 | 0 | 1 | 25.0000% | 75.0000% | 0.0000% | 100.0000% | PASS |
| W02 | ASK:5s | 1 | 2 | 0 | 3 | 1 | 1 | 33.3333% | 66.6667% | 0.0000% | 100.0000% | PASS |
| W03 | BID:1s | 16 | 13 | 11 | 40 | 15 | 27 | 40.0000% | 32.5000% | 27.5000% | 59.2593% | PASS |
| W03 | BID:5s | 16 | 6 | 15 | 37 | 18 | 31 | 43.2432% | 16.2162% | 40.5405% | 51.6129% | PASS |
| W03 | ASK:1s | 13 | 15 | 9 | 37 | 10 | 22 | 35.1351% | 40.5405% | 24.3243% | 59.0909% | PASS |
| W03 | ASK:5s | 13 | 4 | 12 | 29 | 18 | 25 | 44.8276% | 13.7931% | 41.3793% | 52.0000% | PASS |
| W04 | BID:1s | 43 | 19 | 52 | 114 | 21 | 95 | 37.7193% | 16.6667% | 45.6140% | 45.2632% | PASS |
| W04 | BID:5s | 43 | 5 | 61 | 109 | 26 | 104 | 39.4495% | 4.5872% | 55.9633% | 41.3462% | PASS |
| W04 | ASK:1s | 52 | 11 | 39 | 102 | 24 | 91 | 50.9804% | 10.7843% | 38.2353% | 57.1429% | FAIL |
| W04 | ASK:5s | 57 | 3 | 45 | 105 | 21 | 102 | 54.2857% | 2.8571% | 42.8571% | 55.8824% | FAIL |
| W05 | BID:1s | 4 | 3 | 1 | 8 | 3 | 5 | 50.0000% | 37.5000% | 12.5000% | 80.0000% | PASS |
| W05 | BID:5s | 4 | 1 | 1 | 6 | 5 | 5 | 66.6667% | 16.6667% | 16.6667% | 80.0000% | FAIL |
| W05 | ASK:1s | 1 | 4 | 7 | 12 | 3 | 8 | 8.3333% | 33.3333% | 58.3333% | 12.5000% | PASS |
| W05 | ASK:5s | 2 | 0 | 5 | 7 | 8 | 7 | 28.5714% | 0.0000% | 71.4286% | 28.5714% | PASS |
| W06 | BID:1s | 24 | 3 | 37 | 64 | 12 | 61 | 37.5000% | 4.6875% | 57.8125% | 39.3443% | PASS |
| W06 | BID:5s | 21 | 4 | 38 | 63 | 13 | 59 | 33.3333% | 6.3492% | 60.3175% | 35.5932% | PASS |
| W06 | ASK:1s | 26 | 10 | 36 | 72 | 5 | 62 | 36.1111% | 13.8889% | 50.0000% | 41.9355% | PASS |
| W06 | ASK:5s | 37 | 2 | 29 | 68 | 9 | 66 | 54.4118% | 2.9412% | 42.6471% | 56.0606% | FAIL |
| W07 | BID:1s | 3 | 3 | 6 | 12 | 3 | 9 | 25.0000% | 25.0000% | 50.0000% | 33.3333% | PASS |
| W07 | BID:5s | 3 | 0 | 6 | 9 | 6 | 9 | 33.3333% | 0.0000% | 66.6667% | 33.3333% | PASS |
| W07 | ASK:1s | 4 | 1 | 9 | 14 | 4 | 13 | 28.5714% | 7.1429% | 64.2857% | 30.7692% | PASS |
| W07 | ASK:5s | 4 | 0 | 6 | 10 | 8 | 10 | 40.0000% | 0.0000% | 60.0000% | 40.0000% | PASS |
| W08 | BID:1s | 24 | 0 | 6 | 30 | 0 | 30 | 80.0000% | 0.0000% | 20.0000% | 80.0000% | FAIL |
| W08 | BID:5s | 20 | 0 | 10 | 30 | 0 | 30 | 66.6667% | 0.0000% | 33.3333% | 66.6667% | FAIL |
| W08 | ASK:1s | 18 | 1 | 11 | 30 | 0 | 29 | 60.0000% | 3.3333% | 36.6667% | 62.0690% | FAIL |
| W08 | ASK:5s | 19 | 0 | 10 | 29 | 1 | 29 | 65.5172% | 0.0000% | 34.4828% | 65.5172% | FAIL |
| W09 | BID:1s | 7 | 0 | 3 | 10 | 1 | 10 | 70.0000% | 0.0000% | 30.0000% | 70.0000% | FAIL |
| W09 | BID:5s | 8 | 0 | 3 | 11 | 0 | 11 | 72.7273% | 0.0000% | 27.2727% | 72.7273% | FAIL |
| W09 | ASK:1s | 1 | 1 | 3 | 5 | 0 | 4 | 20.0000% | 20.0000% | 60.0000% | 25.0000% | PASS |
| W09 | ASK:5s | 1 | 0 | 4 | 5 | 0 | 5 | 20.0000% | 0.0000% | 80.0000% | 20.0000% | PASS |

### 6.2 B/C/D: sottocondizioni — replay

| W | Cella | n | B campioni | Median bps | Tol bps | C | Ratio D | D |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | BID:1s | 64 | PASS | 0 | 3 | PASS | 0.359375 | PASS |
| W01 | BID:5s | 54 | PASS | -1.29834333 | 3 | PASS | 0.537037037 | FAIL |
| W01 | ASK:1s | 51 | PASS | 0 | 3 | PASS | 0.450980392 | PASS |
| W01 | ASK:5s | 51 | PASS | -1.29377519 | 3 | PASS | 0.529411765 | FAIL |
| W02 | BID:1s | 6 | NOT_EVALUABLE | 0 | 3 | PASS | 0 | PASS |
| W02 | BID:5s | 4 | NOT_EVALUABLE | 1.37064962 | 3 | PASS | 0 | PASS |
| W02 | ASK:1s | 4 | NOT_EVALUABLE | 0 | 3 | PASS | 0.25 | PASS |
| W02 | ASK:5s | 3 | NOT_EVALUABLE | 0 | 3 | PASS | 0.333333333 | PASS |
| W03 | BID:1s | 40 | PASS | 0 | 3 | PASS | 0.4 | PASS |
| W03 | BID:5s | 37 | PASS | 0 | 3 | PASS | 0.432432432 | PASS |
| W03 | ASK:1s | 37 | PASS | 0 | 3 | PASS | 0.351351351 | PASS |
| W03 | ASK:5s | 29 | PASS | 0 | 3 | PASS | 0.448275862 | PASS |
| W04 | BID:1s | 114 | PASS | 0 | 2.51290721 | PASS | 0.377192982 | PASS |
| W04 | BID:5s | 109 | PASS | 0.683265089 | 2.51290721 | PASS | 0.394495413 | PASS |
| W04 | ASK:1s | 102 | PASS | -0.34203648 | 2.51290721 | PASS | 0.509803922 | FAIL |
| W04 | ASK:5s | 105 | PASS | -0.229099846 | 2.51290721 | PASS | 0.542857143 | FAIL |
| W05 | BID:1s | 8 | NOT_EVALUABLE | -0.205139266 | 2.64841299 | PASS | 0.5 | PASS |
| W05 | BID:5s | 6 | NOT_EVALUABLE | -2.84199164 | 2.64841299 | FAIL | 0.666666667 | FAIL |
| W05 | ASK:1s | 12 | PASS | 0.408933938 | 2.64841299 | PASS | 0.0833333333 | PASS |
| W05 | ASK:5s | 7 | NOT_EVALUABLE | 0.408908741 | 2.64841299 | PASS | 0.285714286 | PASS |
| W06 | BID:1s | 64 | PASS | 0.636870144 | 1.6117594 | PASS | 0.375 | PASS |
| W06 | BID:5s | 63 | PASS | 1.28664234 | 1.6117594 | PASS | 0.333333333 | PASS |
| W06 | ASK:1s | 72 | PASS | 5.66657832e-13 | 1.6117594 | PASS | 0.361111111 | PASS |
| W06 | ASK:5s | 68 | PASS | -0.955042773 | 1.6117594 | PASS | 0.544117647 | FAIL |
| W07 | BID:1s | 12 | PASS | 0.207617287 | 2.49314385 | PASS | 0.25 | PASS |
| W07 | BID:5s | 9 | NOT_EVALUABLE | 2.49089045 | 2.49314385 | PASS | 0.333333333 | PASS |
| W07 | ASK:1s | 14 | PASS | 0.415520217 | 2.49314385 | PASS | 0.285714286 | PASS |
| W07 | ASK:5s | 10 | PASS | 0.829523371 | 2.49314385 | PASS | 0.4 | PASS |
| W08 | BID:1s | 30 | PASS | -5.08138389 | 2.44573525 | FAIL | 0.8 | FAIL |
| W08 | BID:5s | 30 | PASS | -8.86669139 | 2.44573525 | FAIL | 0.666666667 | FAIL |
| W08 | ASK:1s | 30 | PASS | -1.84752942 | 2.44573525 | PASS | 0.6 | FAIL |
| W08 | ASK:5s | 29 | PASS | -8.93579787 | 2.44573525 | FAIL | 0.655172414 | FAIL |
| W09 | BID:1s | 10 | PASS | -2.02455796 | 0.338730438 | FAIL | 0.7 | FAIL |
| W09 | BID:5s | 11 | PASS | -2.02777233 | 0.338730438 | FAIL | 0.727272727 | FAIL |
| W09 | ASK:1s | 5 | NOT_EVALUABLE | 0.674971366 | 0.338730438 | PASS | 0.2 | PASS |
| W09 | ASK:5s | 5 | NOT_EVALUABLE | 4.0498282 | 0.338730438 | PASS | 0.2 | PASS |

### 6.3 Durata, touch, release e blocking — replay

| W | Durata min | B durata | Touch BID | E BID | Touch ASK | E ASK | Release | F | BID blocked | G |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | 15.2323797 | NOT_EVALUABLE | 0.0757575758 | FAIL | 0.0833333333 | FAIL | 0.956862775 | PASS | 0.149030162 | PASS |
| W02 | 15.2315527 | NOT_EVALUABLE | 0.125 | FAIL | 0.25 | PASS | 0.499563247 | PASS | 0.233621766 | PASS |
| W03 | 15.2285078 | NOT_EVALUABLE | 0.163636364 | FAIL | 0.0212765957 | FAIL | 0.999542529 | PASS | 0.256201575 | PASS |
| W04 | 30.2339256 | PASS | 0.133333333 | FAIL | 0.0634920635 | FAIL | 0.976848825 | PASS | 0.175751402 | PASS |
| W05 | 30.2389785 | PASS | 0.818181818 | PASS | 0.333333333 | PASS | 0.818571383 | PASS | 0.92989835 | FAIL |
| W06 | 30.2357038 | PASS | 0.473684211 | PASS | 0.272727273 | PASS | 0.999283913 | PASS | 0.266782179 | PASS |
| W07 | 30.1835132 | PASS | 0.866666667 | PASS | 0.277777778 | PASS | 0.866292477 | PASS | 0.917573352 | FAIL |
| W08 | 30.1819491 | PASS | 0.3 | PASS | 0.333333333 | PASS | 0.944176367 | PASS | 0.334199413 | PASS |
| W09 | 30.1797454 | PASS | 0.454545455 | PASS | 0.8 | PASS | 0.584853903 | PASS | 0.344664296 | PASS |

Le ragioni integrali del replay sono riportate nell’appendice. I risultati restano esplorativi; non si calcola una percentuale unica di PASS mescolando queste nove finestre con le finestre pulite. DOT e ZRO osservati in sessioni diverse restano finestre distinte, senza pretendere indipendenza statistica.

Nel replay CT/1s ha z=43.75% BID e 31.37% ASK: D passa con p_negative sotto 0.50 mentre q supera 0.60; le due celle a 5s falliscono D. ZRO della prima sessione ha C e D PASS in tutte le celle, con q>0.50 in ciascuna, ma la durata di circa 15.23 minuti ed E impediscono un esito valutabile/passante. CRV ha C/D PASS, ma solo 6/4/4/3 campioni e durata insufficiente; ASK ha q=1 su un solo nonzero per orizzonte. Sono descrizioni del replay, senza una soglia scelta per z.

DOT nei due replay successivi è limitato sia dal floor (almeno una cella sotto 10) sia da G: BID blocked 92.99% e 91.76%. NMR ha z fra 0% e 3.33%, D FAIL nelle quattro celle e C FAIL in tre: qui i pochi zeri non attenuano sostanzialmente il rapporto. INJ fallisce D ASK/5s; ASTER combina ASK sotto il floor e violazioni C/D BID. F passa nei nove replay; non costituisce una prova di redditività.

## 7. B — Finestre pulite: risultati originali

### 7.1 Le tre finestre della review originaria

| Window | Symbol | A | B | C | D | E | F | G | Outcome ufficiale |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W10 | 龙虾/USDT | PASS | PASS | FAIL | FAIL | FAIL | PASS | PASS | FAIL |
| W11 | MOVR/USDT | PASS | NOT_EVALUABLE | FAIL | FAIL | PASS | PASS | PASS | NOT_EVALUABLE |
| W12 | LYN/USDT | PASS | PASS | PASS | FAIL | PASS | PASS | PASS | FAIL |

### 7.2 Tre finestre successive, tenute separate

| Window | Symbol | A | B | C | D | E | F | G | Outcome ufficiale |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W13 | USELESS/USDT | PASS | NOT_EVALUABLE | PASS | FAIL | FAIL | PASS | PASS | NOT_EVALUABLE |
| W14 | MBG/USDT | PASS | NOT_EVALUABLE | PASS | PASS | PASS | PASS | PASS | NOT_EVALUABLE |
| W15 | SAND/USDT | PASS | NOT_EVALUABLE | FAIL | FAIL | PASS | PASS | PASS | NOT_EVALUABLE |

Tutte e sei hanno piano anteriore alla cattura e result/reasons/metriche originali concordanti. Per W13–W15 permane la discrepanza letterale del path journal descritta al §3.3. Il dato successivo non cambia il denominatore delle tre finestre della review.

### 7.3 Segni autentici e riconciliazione con R2 originale

| W | Cella | Neg | Zero | Pos | Valid | Missing | Nonzero | p_negative = D originale | z | p_positive | q | D |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W10 | BID:1s | 20 | 2 | 12 | 34 | 0 | 32 | 58.8235% | 5.8824% | 35.2941% | 62.5000% | FAIL |
| W10 | BID:5s | 19 | 0 | 15 | 34 | 0 | 34 | 55.8824% | 0.0000% | 44.1176% | 55.8824% | FAIL |
| W10 | ASK:1s | 15 | 1 | 5 | 21 | 0 | 20 | 71.4286% | 4.7619% | 23.8095% | 75.0000% | FAIL |
| W10 | ASK:5s | 13 | 0 | 8 | 21 | 0 | 21 | 61.9048% | 0.0000% | 38.0952% | 61.9048% | FAIL |
| W11 | BID:1s | 3 | 1 | 2 | 6 | 1 | 5 | 50.0000% | 16.6667% | 33.3333% | 60.0000% | PASS |
| W11 | BID:5s | 6 | 0 | 1 | 7 | 0 | 7 | 85.7143% | 0.0000% | 14.2857% | 85.7143% | FAIL |
| W11 | ASK:1s | 2 | 0 | 3 | 5 | 1 | 5 | 40.0000% | 0.0000% | 60.0000% | 40.0000% | PASS |
| W11 | ASK:5s | 1 | 0 | 2 | 3 | 3 | 3 | 33.3333% | 0.0000% | 66.6667% | 33.3333% | PASS |
| W12 | BID:1s | 20 | 10 | 6 | 36 | 9 | 26 | 55.5556% | 27.7778% | 16.6667% | 76.9231% | FAIL |
| W12 | BID:5s | 17 | 2 | 15 | 34 | 11 | 32 | 50.0000% | 5.8824% | 44.1176% | 53.1250% | PASS |
| W12 | ASK:1s | 17 | 14 | 12 | 43 | 7 | 29 | 39.5349% | 32.5581% | 27.9070% | 58.6207% | PASS |
| W12 | ASK:5s | 24 | 8 | 9 | 41 | 9 | 33 | 58.5366% | 19.5122% | 21.9512% | 72.7273% | FAIL |
| W13 | BID:1s | 3 | 1 | 5 | 9 | 0 | 8 | 33.3333% | 11.1111% | 55.5556% | 37.5000% | PASS |
| W13 | BID:5s | 4 | 0 | 5 | 9 | 0 | 9 | 44.4444% | 0.0000% | 55.5556% | 44.4444% | PASS |
| W13 | ASK:1s | 4 | 0 | 2 | 6 | 0 | 6 | 66.6667% | 0.0000% | 33.3333% | 66.6667% | FAIL |
| W13 | ASK:5s | 2 | 0 | 4 | 6 | 0 | 6 | 33.3333% | 0.0000% | 66.6667% | 33.3333% | PASS |
| W14 | BID:1s | 0 | 2 | 0 | 2 | 6 | 0 | 0.0000% | 100.0000% | 0.0000% | NOT_EVALUABLE | PASS |
| W14 | BID:5s | 0 | 0 | 1 | 1 | 7 | 1 | 0.0000% | 0.0000% | 100.0000% | 0.0000% | PASS |
| W14 | ASK:1s | 0 | 9 | 0 | 9 | 9 | 0 | 0.0000% | 100.0000% | 0.0000% | NOT_EVALUABLE | PASS |
| W14 | ASK:5s | 0 | 5 | 0 | 5 | 13 | 0 | 0.0000% | 100.0000% | 0.0000% | NOT_EVALUABLE | PASS |
| W15 | BID:1s | 1 | 3 | 4 | 8 | 1 | 5 | 12.5000% | 37.5000% | 50.0000% | 20.0000% | PASS |
| W15 | BID:5s | 5 | 0 | 4 | 9 | 0 | 9 | 55.5556% | 0.0000% | 44.4444% | 55.5556% | FAIL |
| W15 | ASK:1s | 3 | 0 | 1 | 4 | 1 | 4 | 75.0000% | 0.0000% | 25.0000% | 75.0000% | FAIL |
| W15 | ASK:5s | 2 | 0 | 3 | 5 | 0 | 5 | 40.0000% | 0.0000% | 60.0000% | 40.0000% | PASS |

Per ciascuna riga `Valid` = `valid_post_fill_move_{horizon}s_samples` originale e `p_negative` = `negative_post_fill_move_{horizon}s_ratio` originale: **24/24 MATCH**. La presenza di `Missing` riduce il denominatore in modo diverso fra 1s/5s; non si impone un unico n al mercato. Per MBG BID/1s, ASK/1s e ASK/5s tutti i movimenti validi sono zero: q=`NOT_EVALUABLE`, non zero o 0.5.

### 7.4 B/C/D: quattro celle originali distinte

| W | Cella | n | B campioni | Median bps | Tol bps | C | Ratio D | D |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W10 | BID:1s | 34 | PASS | -2.38655282 | 3 | PASS | 0.588235294 | FAIL |
| W10 | BID:5s | 34 | PASS | -3.04982591 | 3 | FAIL | 0.558823529 | FAIL |
| W10 | ASK:1s | 21 | PASS | -1.4909185 | 3 | PASS | 0.714285714 | FAIL |
| W10 | ASK:5s | 21 | PASS | -1.76629713 | 3 | PASS | 0.619047619 | FAIL |
| W11 | BID:1s | 6 | NOT_EVALUABLE | -0.265289368 | 1.86239557 | PASS | 0.5 | PASS |
| W11 | BID:5s | 7 | NOT_EVALUABLE | -8.3085855 | 1.86239557 | FAIL | 0.857142857 | FAIL |
| W11 | ASK:1s | 5 | NOT_EVALUABLE | 2.92691198 | 1.86239557 | PASS | 0.4 | PASS |
| W11 | ASK:5s | 3 | NOT_EVALUABLE | 2.13879622 | 1.86239557 | PASS | 0.333333333 | PASS |
| W12 | BID:1s | 36 | PASS | -2.48028785 | 3 | PASS | 0.555555556 | FAIL |
| W12 | BID:5s | 34 | PASS | -8.47766302e-13 | 3 | PASS | 0.5 | PASS |
| W12 | ASK:1s | 43 | PASS | 0 | 3 | PASS | 0.395348837 | PASS |
| W12 | ASK:5s | 41 | PASS | -2.49737719 | 3 | PASS | 0.585365854 | FAIL |
| W13 | BID:1s | 9 | NOT_EVALUABLE | 0.63398855 | 3 | PASS | 0.333333333 | PASS |
| W13 | BID:5s | 9 | NOT_EVALUABLE | 1.29209814 | 3 | PASS | 0.444444444 | PASS |
| W13 | ASK:1s | 6 | NOT_EVALUABLE | -1.22202007 | 3 | PASS | 0.666666667 | FAIL |
| W13 | ASK:5s | 6 | NOT_EVALUABLE | 1.41784106 | 3 | PASS | 0.333333333 | PASS |
| W14 | BID:1s | 2 | NOT_EVALUABLE | 0 | 3 | PASS | 0 | PASS |
| W14 | BID:5s | 1 | NOT_EVALUABLE | 4.84172357 | 3 | PASS | 0 | PASS |
| W14 | ASK:1s | 9 | NOT_EVALUABLE | 0 | 3 | PASS | 0 | PASS |
| W14 | ASK:5s | 5 | NOT_EVALUABLE | 0 | 3 | PASS | 0 | PASS |
| W15 | BID:1s | 8 | NOT_EVALUABLE | 0.345002445 | 3 | PASS | 0.125 | PASS |
| W15 | BID:5s | 9 | NOT_EVALUABLE | -0.688295665 | 3 | PASS | 0.555555556 | FAIL |
| W15 | ASK:1s | 4 | NOT_EVALUABLE | -4.14695085 | 3 | FAIL | 0.75 | FAIL |
| W15 | ASK:5s | 5 | NOT_EVALUABLE | 2.74793868 | 3 | PASS | 0.4 | PASS |

### 7.5 Durata ed E/F/G originali

| W | Durata min | B durata | Touch BID | E BID | Touch ASK | E ASK | Release | F | BID blocked | G |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W10 | 30.1961211 | PASS | 0.382352941 | PASS | 0.19047619 | FAIL | 0.976971202 | PASS | 0.193917192 | PASS |
| W11 | 30.1944452 | PASS | 0.428571429 | PASS | 0.666666667 | PASS | 0.725811277 | PASS | 0.592672062 | PASS |
| W12 | 30.1970904 | PASS | 0.644444444 | PASS | 0.44 | PASS | 0.998507655 | PASS | 0.452806835 | PASS |
| W13 | 30.3974795 | PASS | 0 | FAIL | 0 | FAIL | 0.713259665 | PASS | 0.16191477 | PASS |
| W14 | 30.3282183 | PASS | 0.875 | PASS | 1 | PASS | 0.586825868 | PASS | 0.500699931 | PASS |
| W15 | 30.3978564 | PASS | 0.444444444 | PASS | 0.8 | PASS | 0.713073892 | PASS | 0.035695662 | PASS |

La durata passa per tutte e sei; il floor passa soltanto per 龙虾 e LYN. Non basta che l’intervallo UTC della cattura sia lungo: B legge l’osservazione monotonic del simbolo. F e G passano per tutti questi sei report, pur senza autorizzare alcuna conclusione economica.

### 7.6 Perché zero candidati nelle tre finestre originarie

- **龙虾 (W10):** C fallisce BID/5s (−3.04982591 bps < −3); D fallisce tutte le quattro celle (58.82%, 55.88%, 71.43%, 61.90%); E fallisce ASK (0.19047619 < 0.25). Non c’è un singolo ostacolo da attribuire al mercato.
- **MOVR (W11):** i validi sono 6/7/5/3, tutti sotto 10: esito ufficiale `NOT_EVALUABLE`. In più C e D falliscono BID/5s. Queste violazioni non sostituiscono il risultato ufficiale con FAIL.
- **LYN (W12):** C/E/F/G e B passano, ma D fallisce BID/1s e ASK/5s. BID/5s è esattamente 0.50 e passa. ASK/1s passa con p_negative=17/43 (39.5349%), mentre z=14/43 (32.5581%) e q=17/29 (58.6207%): il rapporto sul totale e quello sui non zero raccontano aspetti diversi.

Nelle finestre successive USELESS conserva D ASK/1s ed E entrambi i lati in FAIL; SAND conserva C ASK/1s e D BID/5s/ASK/1s in FAIL; MBG ha C e D entrambi PASS ma solo 2/1/9/5 validi. Il risultato ufficiale per ciascuna è NOT_EVALUABLE, con nessuna nuova promozione.

## 8. Interpretazione descrittiva degli zeri

Gli esempi LYN e MBG mostrano come gli zeri riducano `p_negative` rispetto a q o rendano q indefinito. MBG ha tre celle con z=100% e una con z=0% basata su un solo campione; il quadro non misura una robusta simmetria dei segni. D ed eventualmente C possono passare numericamente anche quando il campione è insufficiente o composto quasi soltanto da zeri. Le altre condizioni e la precedenza dell’evidenza insufficiente impediscono il PASS ufficiale.

Queste sono frequenze empiriche di **post-fill simulati dal proxy su capture storiche**, non misure della frequenza dei fill o dei pareggi dell’intero exchange. Non si sceglie una soglia di z dopo i dati, non si stima la dipendenza reale e non si dichiara che z elevato migliori execution quality. La discrezione del prezzo, l’orizzonte breve, le regole di selezione del futuro book e la rappresentazione numerica sono possibili fattori, senza attribuzione causale. Le quattro celle condividono catture/fill e gli orizzonti si sovrappongono: nessun pooling IID, test post-hoc o intervallo binomiale ingenuo.

Il precedente studio di potenza sintetico distingue q e z sotto ipotesi preregistrate; questi dati sono descrittivi e selezionati, non una conferma della sua parametrizzazione o una stima trasferibile della correlazione. Non reinterpretano le calibrazioni come clean test.

## 9. Tick size e rappresentatività della reference cell

Prezzo di riferimento: primo **book valido** del simbolo nella raw, non prezzo medio o una presunta quote eseguibile. Δ teorica = mid × 3/10000 in unità quote/base. Il median spread R2 è osservato durante la finestra. Nessuna precisione/tick storico autorevole è disponibile per questi simboli: gli export universe originali conservano id/base/quote/spot/active/info.orderTypes e omettono precision/tick; R2 dichiara `tick_sizes={}`. Tick e rapporto tick/Δ sono quindi `NOT_VERIFIED`, non zero.

| W | Symbol | Primo mid valido | Raw file_index | Δ a 3 bps | Spread R2 p50 bps | Tick storico | tick/Δ | n BID1/BID5/ASK1/ASK5 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W01 | CT/USDT | 0.3868 | 296 | 0.00011604 | 23.3251263 | NOT_VERIFIED | NOT_VERIFIED | 64/54/51/51 |
| W02 | CRV/USDT | 0.3651 | 468 | 0.00010953 | 13.6892539 | NOT_VERIFIED | NOT_VERIFIED | 6/4/4/3 |
| W03 | ZRO/USDT | 2.11045 | 304 | 0.000633135 | 13.8197241 | NOT_VERIFIED | NOT_VERIFIED | 40/37/37/29 |
| W04 | ZRO/USDT | 2.16945 | 325 | 0.000650835 | 10.0516288 | NOT_VERIFIED | NOT_VERIFIED | 114/109/102/105 |
| W05 | DOT/USDT | 1.2337 | 378 | 0.00037011 | 10.593652 | NOT_VERIFIED | NOT_VERIFIED | 8/6/12/7 |
| W06 | INJ/USDT | 7.753 | 450 | 0.0023259 | 6.44703759 | NOT_VERIFIED | NOT_VERIFIED | 64/63/72/68 |
| W07 | DOT/USDT | 1.20345 | 326 | 0.000361035 | 9.97257542 | NOT_VERIFIED | NOT_VERIFIED | 12/9/14/10 |
| W08 | NMR/USDT | 16.5375 | 266 | 0.00496125 | 9.782941 | NOT_VERIFIED | NOT_VERIFIED | 30/30/30/29 |
| W09 | ASTER/USDT | 0.74325 | 278 | 0.000222975 | 1.35492175 | NOT_VERIFIED | NOT_VERIFIED | 10/11/5/5 |
| W10 | 龙虾/USDT | 0.0640105 | 241 | 1.920315e-05 | 21.5888114 | NOT_VERIFIED | NOT_VERIFIED | 34/34/21/21 |
| W11 | MOVR/USDT | 1.90455 | 256 | 0.000571365 | 7.44958229 | NOT_VERIFIED | NOT_VERIFIED | 6/7/5/3 |
| W12 | LYN/USDT | 0.019905 | 376 | 5.9715e-06 | 19.9302441 | NOT_VERIFIED | NOT_VERIFIED | 36/34/43/41 |
| W13 | USELESS/USDT | 0.2123485 | 240 | 6.370455e-05 | 21.0488149 | NOT_VERIFIED | NOT_VERIFIED | 9/9/6/6 |
| W14 | MBG/USDT | 0.1033 | 943 | 3.099e-05 | 19.3610842 | NOT_VERIFIED | NOT_VERIFIED | 2/1/9/5 |
| W15 | SAND/USDT | 0.072405 | 267 | 2.17215e-05 | 18.0242634 | NOT_VERIFIED | NOT_VERIFIED | 8/9/4/5 |

W01–W09: spread e n sono quelli del replay retrospettivo; W10–W15: originali. `quote_price()` calcola CONTINUOUS senza arrotondamento; soltanto un tick USER_SUPPLIED esplicito arrotonda BID down e ASK up (`quote_distance_fill_proxy.py:294–302`). Non si deduce un tick da passi osservati e non si dichiara impossibile una quote dal solo prezzo. Per giudicare eseguibilità reale servono precisioni/filtri storici autorevoli e un contratto di esecuzione distinto; qui non si cambia tick mode.

## 10. Rank, spread e volume del prescreen originale

Le righe seguenti sono copiate dagli artefatti originali hash-bound al BATCH_PLANNED; nessun riordinamento. Prescreen spread e spread R2 hanno istante/definizione diversi. Il rank rappresenta l’ordine originale completo; LYN rank 4 è coerente con skip del rank 3 nel piano. Per le calibrazioni manca un prescreen legato a un batch originale: rank/spread/volume prescreen sono `NOT_AVAILABLE`. Non si usa un prescreen successivo per attribuirli retroattivamente.

| W | Symbol | Rank originale | Spread prescreen bps | Quote volume originale | C | D | E | B | Gate |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| W10 | 龙虾/USDT | 1 | 22.7379949 | 3267748.97 | FAIL | FAIL | FAIL | PASS | FAIL |
| W11 | MOVR/USDT | 2 | 21.5307864 | 553174.049 | FAIL | FAIL | PASS | NOT_EVALUABLE | NOT_EVALUABLE |
| W12 | LYN/USDT | 4 | 20.0702459 | 2761419.22 | PASS | FAIL | PASS | PASS | FAIL |
| W13 | USELESS/USDT | 2 | 22.6591262 | 685918.785 | PASS | FAIL | FAIL | NOT_EVALUABLE | NOT_EVALUABLE |
| W14 | MBG/USDT | 5 | 19.3610842 | 2230667.3 | PASS | PASS | PASS | NOT_EVALUABLE | NOT_EVALUABLE |
| W15 | SAND/USDT | 6 | 16.5929204 | 593579.603 | FAIL | FAIL | PASS | NOT_EVALUABLE | NOT_EVALUABLE |

Nessuno di questi dati giustifica reranking, soglie diverse o un giudizio economico sul prescreen. Le capture valide sono solo cinque sessioni, i clean test solo due gruppi di tre simboli, già selezionati dai filtri e dalla memoria del registry.

## 11. Limiti e misure necessarie

- Mancano R2 e journal **storici** delle nove calibrazioni e il loro Git; il replay chiarisce il contratto congelato sui raw, non recupera decisioni assenti. Un raw della terza calibrazione ha SHA registrato nell’audit ma nessuna dichiarazione raw storica trovata: la sua autenticità è supportata da summary hash-bound e validazioni/identità, con questo limite esplicito.
- Il secondo journal clean ha contenuto verificato ma path dichiarato non disponibile. Nessun mismatch di hash, campioni o metriche è stato nascosto; non si attribuisce al path assente una verifica positiva.
- I clean sono selezionati, pochi e potenzialmente dipendenti; insufficienza di campioni domina quattro dei sei esiti. Non si inferisce potenza empirica del gate, correlazione di popolazione, probabilità di PASS futuro o performance economica.
- Il proxy è queue-free, con prezzi CONTINUOUS: non è esecuzione exchange/Paper, non incorpora in questo audit fees, slippage, queue reale o P&L. Il PASS intero richiede tutti i criteri, quindi il PASS di D non basta.
- Per una stima successiva servirebbero, sotto un nuovo protocollo esplicito: prezzi/filtri/tick storici autenticati; finestre preregistrate e ripetute; lineage e identificativi per allineare fill/lati/orizzonti; numero di campioni validi e missing per cella; distribuzione degli zeri per regime; dipendenza temporale e fra celle con numerosità effettiva; separazione fra calibrazione e holdout; queue/latency/fees/esecuzione autentica per qualsiasi futura domanda economica. Questo audit non avvia tale lavoro.

## 12. Verifiche e scope finale

- Test focalizzati: `python -B -m pytest -p no:cacheprovider research/research_tests/test_discovery_empirical_audit.py -q` → **25 passed** (0.12 s).
- Suite offline completa finale: `python -B run_tests.py` → **2708/2708**, `OK` (174.189 s); aumento di **25 test**, nessun test preesistente indebolito.
- Review interna: identità/coorti/esclusioni; confronto di versioni congelate; raw/summary/header/footer; SHA dei riferimenti; exact reference selection; interi/rapporti/zeri; precedenza del gate; original/replay separati; path journal divergente esplicito. 24/24 confronti originali e 36/36 confronti interni dei replay coerenti; 6/6 concordanze result/reasons/metriche del registry.
- Hash finali uguali al manifest iniziale per ogni file preesistente: `GATE_CONFIG`, Discovery Gate, R2, prescreen, TTL, batch size, campagne, registry, raw, summary, report, cache/state, OMS/Paper/Risk e roadmap invariati. I due diff dell’utente restano identici e non staged.
- Nessuna rete/API/WebSocket/exchange, nuova capture, ordine, strategia, campagna avviata/ripresa, dichiarazione di edge o attività Recovery. Nessun push. Un solo commit dell’audit, soltanto i tre nuovi file autorizzati; artefatti temporanei isolati fuori dal repository.

**Verdetto:** nelle tre finestre pulite della review, zero candidati deriva da vincoli multidimensionali e insufficienza dell’evidenza, non da D soltanto. Gli zeri attenuano D in alcune celle autentiche e possono renderlo numericamente permissivo con q sfavorevole o indefinito; il floor dei campioni e gli altri criteri restano determinanti. Le calibrazioni rimangono esplorative e le evidenze successive separate. Nessuna modifica automatica del Discovery Gate.

## Appendice A. Ragioni complete: ufficiali e replay distinti

### W01 CT/USDT — REPLAY RETROSPETTIVO; ufficiale EXCLUDED_FROM_CAMPAIGN_TESTS

```text
ASK_TOUCH_RATIO_BELOW_MINIMUM
BID_TOUCH_RATIO_BELOW_MINIMUM
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:5s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:5s
OBSERVATION_TOO_SHORT
```

### W02 CRV/USDT — REPLAY RETROSPETTIVO; ufficiale EXCLUDED_FROM_CAMPAIGN_TESTS

```text
BID_TOUCH_RATIO_BELOW_MINIMUM
INSUFFICIENT_SAMPLES:ASK:1s
INSUFFICIENT_SAMPLES:ASK:5s
INSUFFICIENT_SAMPLES:BID:1s
INSUFFICIENT_SAMPLES:BID:5s
OBSERVATION_TOO_SHORT
```

### W03 ZRO/USDT — REPLAY RETROSPETTIVO; ufficiale EXCLUDED_FROM_CAMPAIGN_TESTS

```text
ASK_TOUCH_RATIO_BELOW_MINIMUM
BID_TOUCH_RATIO_BELOW_MINIMUM
OBSERVATION_TOO_SHORT
```

### W04 ZRO/USDT — REPLAY RETROSPETTIVO; ufficiale EXCLUDED_FROM_CAMPAIGN_TESTS

```text
ASK_TOUCH_RATIO_BELOW_MINIMUM
BID_TOUCH_RATIO_BELOW_MINIMUM
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:1s
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:5s
```

### W05 DOT/USDT — REPLAY RETROSPETTIVO; ufficiale EXCLUDED_FROM_CAMPAIGN_TESTS

```text
BID_BLOCKED_FRACTION_ABOVE_MAXIMUM
INSUFFICIENT_SAMPLES:ASK:5s
INSUFFICIENT_SAMPLES:BID:1s
INSUFFICIENT_SAMPLES:BID:5s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:5s
POST_FILL_MEDIAN_BELOW_TOLERANCE:BID:5s
```

### W06 INJ/USDT — REPLAY RETROSPETTIVO; ufficiale EXCLUDED_FROM_CAMPAIGN_TESTS

```text
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:5s
```

### W07 DOT/USDT — REPLAY RETROSPETTIVO; ufficiale EXCLUDED_FROM_CAMPAIGN_TESTS

```text
BID_BLOCKED_FRACTION_ABOVE_MAXIMUM
INSUFFICIENT_SAMPLES:BID:5s
```

### W08 NMR/USDT — REPLAY RETROSPETTIVO; ufficiale EXCLUDED_FROM_CAMPAIGN_TESTS

```text
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:1s
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:5s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:1s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:5s
POST_FILL_MEDIAN_BELOW_TOLERANCE:ASK:5s
POST_FILL_MEDIAN_BELOW_TOLERANCE:BID:1s
POST_FILL_MEDIAN_BELOW_TOLERANCE:BID:5s
```

### W09 ASTER/USDT — REPLAY RETROSPETTIVO; ufficiale EXCLUDED_FROM_CAMPAIGN_TESTS

```text
INSUFFICIENT_SAMPLES:ASK:1s
INSUFFICIENT_SAMPLES:ASK:5s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:1s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:5s
POST_FILL_MEDIAN_BELOW_TOLERANCE:BID:1s
POST_FILL_MEDIAN_BELOW_TOLERANCE:BID:5s
```

### W10 龙虾/USDT — UFFICIALI, concordanti col registry

```text
ASK_TOUCH_RATIO_BELOW_MINIMUM
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:1s
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:5s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:1s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:5s
POST_FILL_MEDIAN_BELOW_TOLERANCE:BID:5s
```

### W11 MOVR/USDT — UFFICIALI, concordanti col registry

```text
INSUFFICIENT_SAMPLES:ASK:1s
INSUFFICIENT_SAMPLES:ASK:5s
INSUFFICIENT_SAMPLES:BID:1s
INSUFFICIENT_SAMPLES:BID:5s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:5s
POST_FILL_MEDIAN_BELOW_TOLERANCE:BID:5s
```

### W12 LYN/USDT — UFFICIALI, concordanti col registry

```text
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:5s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:1s
```

### W13 USELESS/USDT — UFFICIALI, concordanti col registry

```text
ASK_TOUCH_RATIO_BELOW_MINIMUM
BID_TOUCH_RATIO_BELOW_MINIMUM
INSUFFICIENT_SAMPLES:ASK:1s
INSUFFICIENT_SAMPLES:ASK:5s
INSUFFICIENT_SAMPLES:BID:1s
INSUFFICIENT_SAMPLES:BID:5s
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:1s
```

### W14 MBG/USDT — UFFICIALI, concordanti col registry

```text
INSUFFICIENT_SAMPLES:ASK:1s
INSUFFICIENT_SAMPLES:ASK:5s
INSUFFICIENT_SAMPLES:BID:1s
INSUFFICIENT_SAMPLES:BID:5s
```

### W15 SAND/USDT — UFFICIALI, concordanti col registry

```text
INSUFFICIENT_SAMPLES:ASK:1s
INSUFFICIENT_SAMPLES:ASK:5s
INSUFFICIENT_SAMPLES:BID:1s
INSUFFICIENT_SAMPLES:BID:5s
NEGATIVE_RATIO_ABOVE_MAXIMUM:ASK:1s
NEGATIVE_RATIO_ABOVE_MAXIMUM:BID:5s
POST_FILL_MEDIAN_BELOW_TOLERANCE:ASK:1s
```

## Appendice B. Fonti, path e SHA-256

Root repository: `C:/Users/flavi/Documents/Python/Progetti/trading_bot`. I path sotto questa root sono riportati relativi per portabilità; gli artefatti isolati restano assoluti. Ogni digest è completo, calcolato sui byte. “Registrato ora” non equivale a una dichiarazione SHA storica.

### Fonte F01

- Path: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/0069d3aa593746deae86b29a2ba06ee8/audit_r2.json`
- Uso: AUDIT_REPLAY:0069d3aa593746deae86b29a2ba06ee8:report.
- SHA dichiarato: `NOT_AVAILABLE`.
- SHA osservato: `00ddeec15ca7daec4957c5c4e15f7115d3a73f16ff858ccc931c8ced95df91f8`; stato `HASH_RECORDED_NO_DECLARATION`.

### Fonte F02

- Path: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/0069d3aa593746deae86b29a2ba06ee8/audit_r2.ledger.jsonl`
- Uso: AUDIT_REPLAY:0069d3aa593746deae86b29a2ba06ee8:journal.
- SHA dichiarato: `38853fa21a54e667229b164379540437149427c747b665ae0551eb8f6ef2049c`.
- SHA osservato: `38853fa21a54e667229b164379540437149427c747b665ae0551eb8f6ef2049c`; stato `VERIFIED`.

### Fonte F03

- Path: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/13b854ad59b141bfa7bab89f70968f96/audit_r2.json`
- Uso: AUDIT_REPLAY:13b854ad59b141bfa7bab89f70968f96:report.
- SHA dichiarato: `NOT_AVAILABLE`.
- SHA osservato: `1a2e5abefd4aa0907eb317c2f42f927b1bc5caf3576ba4468a0054dfa59b0514`; stato `HASH_RECORDED_NO_DECLARATION`.

### Fonte F04

- Path: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/13b854ad59b141bfa7bab89f70968f96/audit_r2.ledger.jsonl`
- Uso: AUDIT_REPLAY:13b854ad59b141bfa7bab89f70968f96:journal.
- SHA dichiarato: `e05ee5d36689ffedda89f28d307288aeb5a88895b246c68bffc651e2f174c474`.
- SHA osservato: `e05ee5d36689ffedda89f28d307288aeb5a88895b246c68bffc651e2f174c474`; stato `VERIFIED`.

### Fonte F05

- Path: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/c81e30571b5c4e3c9894876d958536c9/audit_r2.json`
- Uso: AUDIT_REPLAY:c81e30571b5c4e3c9894876d958536c9:report.
- SHA dichiarato: `NOT_AVAILABLE`.
- SHA osservato: `68eeab87d89c2708993efd48b4965fa1341e6057424d3476c64269000ced3717`; stato `HASH_RECORDED_NO_DECLARATION`.

### Fonte F06

- Path: `C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/empirical_calibration_replay_v1/c81e30571b5c4e3c9894876d958536c9/audit_r2.ledger.jsonl`
- Uso: AUDIT_REPLAY:c81e30571b5c4e3c9894876d958536c9:journal.
- SHA dichiarato: `549136555e057ac139202a0289e9b090124a3a0037df19003dba19f45990903a`.
- SHA osservato: `549136555e057ac139202a0289e9b090124a3a0037df19003dba19f45990903a`; stato `VERIFIED`.

### Fonte F07

- Path: `research/outputs/adoption_v1/captures/validated_ct_crv_zro_20261006.raw.jsonl`
- Uso: W01:Raw, W02:Raw, W03:Raw.
- SHA dichiarato: `d4fbe0893067cec62dceecb90055e24957f1c102b73afb30fc9cacced58bfa83`.
- SHA osservato: `d4fbe0893067cec62dceecb90055e24957f1c102b73afb30fc9cacced58bfa83`; stato `VERIFIED`.

### Fonte F08

- Path: `research/outputs/adoption_v1/captures/validated_ct_crv_zro_20261006.summary.json`
- Uso: registry:2, registry:3, registry:4, W01:Summary, W02:Summary, W03:Summary.
- SHA dichiarato: `b40c9f3accf3a50157a584c291837309711f414b71648d61cd70f85df8930979`.
- SHA osservato: `b40c9f3accf3a50157a584c291837309711f414b71648d61cd70f85df8930979`; stato `VERIFIED`.

### Fonte F09

- Path: `research/outputs/adoption_v1/captures/validated_dot_nmr_aster_20261006_183433.raw.jsonl`
- Uso: W07:Raw, W08:Raw, W09:Raw.
- SHA dichiarato: `NOT_AVAILABLE`.
- SHA osservato: `843de395cba1ac63897637550203909692f8d168e2e8701f675ed903825c1823`; stato `HASH_RECORDED_NO_DECLARATION`.

### Fonte F10

- Path: `research/outputs/adoption_v1/captures/validated_dot_nmr_aster_20261006_183433.summary.json`
- Uso: registry:8, registry:9, registry:10, W07:Summary, W08:Summary, W09:Summary.
- SHA dichiarato: `8bf10b5ec68374571b97648bd987f9fac49061040e43b80e783d283e3b81316a`.
- SHA osservato: `8bf10b5ec68374571b97648bd987f9fac49061040e43b80e783d283e3b81316a`; stato `VERIFIED`.

### Fonte F11

- Path: `research/outputs/adoption_v1/captures/validated_zro_dot_inj_20261006.raw.jsonl`
- Uso: W04:Raw, W05:Raw, W06:Raw.
- SHA dichiarato: `52252d0c147e6674daa06ad088e35d02ae02a53faa90231bfc8cb3e62b106340`.
- SHA osservato: `52252d0c147e6674daa06ad088e35d02ae02a53faa90231bfc8cb3e62b106340`; stato `VERIFIED`.

### Fonte F12

- Path: `research/outputs/adoption_v1/captures/validated_zro_dot_inj_20261006.summary.json`
- Uso: registry:5, registry:6, registry:7, W04:Summary, W05:Summary, W06:Summary.
- SHA dichiarato: `9e90c0d781086dae64889f298ca58b5d6ec55e9cc7b6d567fc85ca471ea3a9b9`.
- SHA osservato: `9e90c0d781086dae64889f298ca58b5d6ec55e9cc7b6d567fc85ca471ea3a9b9`; stato `VERIFIED`.

### Fonte F13

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/capture.raw.jsonl`
- Uso: registry:14.
- SHA dichiarato: `f2cb3a68dac729ec7e916cd6698ff9d96477b054c2fe13cbd38e63be8b0aad93`.
- SHA osservato: `f2cb3a68dac729ec7e916cd6698ff9d96477b054c2fe13cbd38e63be8b0aad93`; stato `VERIFIED`.

### Fonte F14

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/capture.summary.json`
- Uso: registry:14.
- SHA dichiarato: `0a44bf321d87622a7157cd30a965de6684af9c5f0b182848fe17f255ae621152`.
- SHA osservato: `0a44bf321d87622a7157cd30a965de6684af9c5f0b182848fe17f255ae621152`; stato `VERIFIED`.

### Fonte F15

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_055628_923_84a53ad9/prescreen_only.json`
- Uso: registry:13.
- SHA dichiarato: `b21ed2839276cb09261500419989ccb615e563b7b6afe90821bff551c19fdcbb`.
- SHA osservato: `b21ed2839276cb09261500419989ccb615e563b7b6afe90821bff551c19fdcbb`; stato `VERIFIED`.

### Fonte F16

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/capture.raw.jsonl`
- Uso: registry:16, registry:17, registry:18, registry:19, registry:20, registry:21, registry:22, registry:23, registry:24, registry:25, registry:26, registry:27, W10:Raw, W11:Raw, W12:Raw.
- SHA dichiarato: `f513b8cf7d8920f8d081f64f7e5cfc89390c6119ba6fd66c4bd5f106d2e6bf02`.
- SHA osservato: `f513b8cf7d8920f8d081f64f7e5cfc89390c6119ba6fd66c4bd5f106d2e6bf02`; stato `VERIFIED`.

### Fonte F17

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/capture.summary.json`
- Uso: registry:16, registry:17, registry:18, registry:19, registry:20, registry:21, registry:22, registry:23, registry:24, registry:25, registry:26, registry:27, W10:Summary, W11:Summary, W12:Summary.
- SHA dichiarato: `7096ed00ff031940f7786fb4c55bc02ed34be605d2947d80a2bd0d4b99ad2ba3`.
- SHA osservato: `7096ed00ff031940f7786fb4c55bc02ed34be605d2947d80a2bd0d4b99ad2ba3`; stato `VERIFIED`.

### Fonte F18

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/prescreen_only.json`
- Uso: registry:15.
- SHA dichiarato: `45c5589b53b8a69534f7a645c93570e4121abc06988718b69718461f9dcdde1c`.
- SHA osservato: `45c5589b53b8a69534f7a645c93570e4121abc06988718b69718461f9dcdde1c`; stato `VERIFIED`.

### Fonte F19

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/r2.json`
- Uso: registry:16, registry:17, registry:18, registry:19, registry:20, registry:21, registry:22, registry:23, registry:24, registry:25, registry:26, registry:27, W10:R2, W11:R2, W12:R2.
- SHA dichiarato: `2b9cae23494f55ee8ce2bf6cd0b4f8ffa5a420e62a29c7e5cde22b7e4f3995eb`.
- SHA osservato: `2b9cae23494f55ee8ce2bf6cd0b4f8ffa5a420e62a29c7e5cde22b7e4f3995eb`; stato `VERIFIED`.

### Fonte F20

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/clean_20261007_065116_063_f4fc560d/r2.ledger.jsonl`
- Uso: W10:Journal, W11:Journal, W12:Journal.
- SHA dichiarato: `7fdad9edefbf8ad96dbb2034f59b41fdcc5d943f88ac701155e392388a4e33d9`.
- SHA osservato: `7fdad9edefbf8ad96dbb2034f59b41fdcc5d943f88ac701155e392388a4e33d9`; stato `VERIFIED`.

### Fonte F21

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/capture.raw.jsonl`
- Uso: registry:29, registry:30, registry:31, registry:32, registry:33, registry:34, registry:35, registry:36, registry:37, registry:38, registry:39, registry:40, W13:Raw, W14:Raw, W15:Raw.
- SHA dichiarato: `4f591a95840cdec3bfe03651a55367443e02335645eb60fd68c78bc3a80a721f`.
- SHA osservato: `4f591a95840cdec3bfe03651a55367443e02335645eb60fd68c78bc3a80a721f`; stato `VERIFIED`.

### Fonte F22

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/capture.summary.json`
- Uso: registry:29, registry:30, registry:31, registry:32, registry:33, registry:34, registry:35, registry:36, registry:37, registry:38, registry:39, registry:40, W13:Summary, W14:Summary, W15:Summary.
- SHA dichiarato: `ee8b3b685f634b18e7125785057c5b242696e89d115cec852d664dd08ac4a610`.
- SHA osservato: `ee8b3b685f634b18e7125785057c5b242696e89d115cec852d664dd08ac4a610`; stato `VERIFIED`.

### Fonte F23

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/prescreen_only.json`
- Uso: registry:28.
- SHA dichiarato: `7268ca9b4c26a066265a0d4258025f96bc11a78c0a8b7a7a2fdf9b19a5403ee0`.
- SHA osservato: `7268ca9b4c26a066265a0d4258025f96bc11a78c0a8b7a7a2fdf9b19a5403ee0`; stato `VERIFIED`.

### Fonte F24

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/r2.partial/r2.ledger.jsonl`
- Uso: W13:journal path variance, W14:journal path variance, W15:journal path variance.
- SHA dichiarato: `e3e2b45f0ff52a581ce710883660583d9736325f96ca20c3eb31cd1b734181be`.
- SHA osservato: `NOT_AVAILABLE`; stato `NOT_AVAILABLE`.

### Fonte F25

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/r2/r2.json`
- Uso: registry:29, registry:30, registry:31, registry:32, registry:33, registry:34, registry:35, registry:36, registry:37, registry:38, registry:39, registry:40, W13:R2, W14:R2, W15:R2.
- SHA dichiarato: `727f5f2226cf9c50b04bc9f7060f9957bbe639412d02922c4d8cbd27359b113e`.
- SHA osservato: `727f5f2226cf9c50b04bc9f7060f9957bbe639412d02922c4d8cbd27359b113e`; stato `VERIFIED`.

### Fonte F26

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/one_batch_20261007_104127_404_a1fef596/r2/r2.ledger.jsonl`
- Uso: W13:Journal, W13:journal path variance, W14:Journal, W14:journal path variance, W15:Journal, W15:journal path variance.
- SHA dichiarato: `e3e2b45f0ff52a581ce710883660583d9736325f96ca20c3eb31cd1b734181be`.
- SHA osservato: `e3e2b45f0ff52a581ce710883660583d9736325f96ca20c3eb31cd1b734181be`; stato `HASH_VERIFIED_PATH_VARIANT`.

### Fonte F27

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/selector_batch1/pair_selection.json`
- Uso: registry:11, registry:12.
- SHA dichiarato: `b4dd001d7abadbd6a40ece2121e20ec57a0b4c94e320da403517e6f2ce2395d2`.
- SHA osservato: `b4dd001d7abadbd6a40ece2121e20ec57a0b4c94e320da403517e6f2ce2395d2`; stato `VERIFIED`.

### Fonte F28

- Path: `research/outputs/mexc_spot_discovery_20261006_v1/state/exploration_registry.jsonl`
- Uso: registry completo; hash audit.
- SHA dichiarato: `NOT_AVAILABLE`.
- SHA osservato: `18a6e6c5d69d5e87a31649f1303f2a0f69c8bae7e97d8a989ac981953b775e46`; stato `HASH_RECORDED_NO_DECLARATION`.

### Fonte F29

- Path: `research/outputs/quote_distance_fill_proxy_v1/validated_ct_crv_zro_20261006/analysis.json`
- Uso: W01:legacy QUOTE_DISTANCE_FILL_PROXY_V1 (raw provenance only), W02:legacy QUOTE_DISTANCE_FILL_PROXY_V1 (raw provenance only), W03:legacy QUOTE_DISTANCE_FILL_PROXY_V1 (raw provenance only).
- SHA dichiarato: `NOT_AVAILABLE`.
- SHA osservato: `9e8227082454e8d512b7c584c93de34d894f8fbc4ca500bbb563d967de12e4bb`; stato `HASH_RECORDED_NO_DECLARATION`.

### Fonte F30

- Path: `research/outputs/quote_distance_fill_proxy_v2_r1/validated_ct_crv_zro_20261006/report.json`
- Uso: W01:legacy QUOTE_DISTANCE_FILL_PROXY_V2_R1 (raw provenance only), W02:legacy QUOTE_DISTANCE_FILL_PROXY_V2_R1 (raw provenance only), W03:legacy QUOTE_DISTANCE_FILL_PROXY_V2_R1 (raw provenance only).
- SHA dichiarato: `NOT_AVAILABLE`.
- SHA osservato: `4637c78f185a593ccecd4ee421575c953f40dd111edb49cfe7855384b7a27020`; stato `HASH_RECORDED_NO_DECLARATION`.

### Fonte F31

- Path: `research/outputs/quote_distance_fill_proxy_v2_r1/validated_zro_dot_inj_20261006/report.json`
- Uso: W04:legacy QUOTE_DISTANCE_FILL_PROXY_V2_R1 (raw provenance only), W05:legacy QUOTE_DISTANCE_FILL_PROXY_V2_R1 (raw provenance only), W06:legacy QUOTE_DISTANCE_FILL_PROXY_V2_R1 (raw provenance only).
- SHA dichiarato: `NOT_AVAILABLE`.
- SHA osservato: `9a52ee71520cfcaa38b16f766431118a538cb1464b81042075c487a5017384f8`; stato `HASH_RECORDED_NO_DECLARATION`.

Le fonti legacy R1/V1 sono solo supporto di provenance del raw, non sostituti di R2. Il catalogo dei report esistenti distingue `QUOTE_DISTANCE_FILL_PROXY_V1`, `QUOTE_DISTANCE_FILL_PROXY_V2_R1` e `QUOTE_DISTANCE_FILL_PROXY_V2_R2`; i checkpoint sintetici hanno session_id `test` e nessuna identità delle finestre sopra, quindi non sono evidenza empirica.

## Appendice C. Riproduzione offline

Non eseguire componenti capture, selector live o manager mutanti. Con gli stessi byte delle fonti: caricare il registry tramite `Registry.load()`, leggere `campaign()` e selezionare le identità con `window_inventory()`; verificare le fonti tramite `verify_artifact()`; validare raw/summary con il loader pubblico; per ciascun R2 originale chiamare `select_reference()` e `stream_fill_metrics()` con conteggi attesi dal ledger; confrontare ogni cella con `compare_original()`; chiamare `diagnose_gate()` e `registry_concordance()`. Il modulo nuovo non scrive alcun file e non aggiorna alcuno stato.

Per le calibrazioni soltanto, il replay pubblico è equivalente al comando seguente, con RAW, SUMMARY e tre SYMBOLS del manifest e una **nuova directory isolata** per ciascuna sessione (non riutilizzare directory/file già esistenti):

```text
python -B -m research.analyze_quote_distance_fill_proxy_v2_r2
  --input RAW --summary SUMMARY --symbols SYMBOL1 SYMBOL2 SYMBOL3
  --capital-budget-usdt 30 --journal-mode fills
  --output-json NEW_ISOLATED/audit_r2.json
  --output-md NEW_ISOLATED/audit_r2.md
  --output-ledger-jsonl NEW_ISOLATED/audit_r2.ledger.jsonl
```

Nessun `--tick-size` o cambio del grid. Verificare prima i byte dei moduli contro il freeze indicato, poi verificare SHA raw/summary e ogni campo della reference cell nel replay. I suoi rapporti e campioni si confrontano con il suo journal; il confronto con R2 storico originale rimane NOT_AVAILABLE per tutte le calibrazioni. Non registrare o pubblicare il replay come risultato di campagna.
