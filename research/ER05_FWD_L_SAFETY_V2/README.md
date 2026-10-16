# FWD_L_SAFETY_V2 — profilo FWD-L con checkpoint v4 e diagnostica V3

**Verdetto: `QUALIFIED_OFFLINE`** sul percorso dichiarato; `results/QUALIFICATION_SUMMARY.json` ha `criteria_failures` vuoto.

- **Branch:** `fwd-l-v4-profile`, da `master` `0bf9ecd`. **Non integrato su master.**
- **Approvazione:** messaggio dell'utente del 2026-10-16 ("nuovo profilo FWD-L V4 + Diagnostica V3").

## Cosa cambia

`FWD_L_SAFETY_V2` è FWD_L_SAFETY_V1 con lo storage long-run e nient'altro (`safety.py`, `STORAGE`):

| Chiave `owner_inputs` | V1 (congelato) | V2 |
|---|---|---|
| `safety_profile` | `FWD_L_SAFETY_V1` | `FWD_L_SAFETY_V2` |
| `checkpoint_version` | 3 | **4** |
| `execution_diagnostics` | assente (default V2) | **`"V3"`** |

Tutto il resto è V1, controllato dallo stesso codice del validatore:
- le cinque foglie Risk autorizzate e le stesse soglie;
- E3B-4 (hash `f84c827d…c625a` verificato);
- capitale, fee, latenze, timing FWD_L_TIMING_V1 e derivazione completa dell'orizzonte;
- Health, G3 e `incremental_recovery`.

**V1 resta congelato:**
- piano e dichiarazione V1 sono **byte-identici** a master (stessi hash a 20 e a 1800 aperture);
- V1 rifiuta ancora `checkpoint_version` 4;
- l'ordine delle chiavi di V1 è preservato.

Dichiarazione e piano V2 a 1800 aperture: `results/FWD_L_SAFETY_V2.json` e `results/PLAN_DRAFT.json`.

## Qualifica

Fixture temporizzata nativa G3, eseguita col profilo V2 reale, senza varianti di storage. Il gemello di confronto è V1 con diagnostica V3 (accettato dal validatore V1), con la stessa identità di sessione. La campagna è quella della riqualificazione long-run (`lr_timed.py --candidate v4_V3_P2`), più suite, 28 traiettorie e 42 scenari legacy.

**Dati grezzi:** `stark_evidence/fwd_l_safety_v2_20261016/`, 1761 file, 0,96 GB. Il manifest ha SHA256 `7719797e…5e42` (`results/RAW_EVIDENCE.json`). Comandi esatti: `runs.sh` nella stessa cartella.

| Prova | Esito |
|---|---|
| Validatore V2 | accetta ogni piano eseguito; rifiuta checkpoint 3, diagnostica diversa da `"V3"` o assente, chiavi economiche o Risk modificate e nomi di profilo sconosciuti (`test_fwd_safety_v2.py`) |
| Gemelli V1+V3 / V2, 10 scenari | **10/10 EQUIVALENT**, 0 differenze non dichiarate. Le uniche differenze dichiarate sono nell'header: profilo, versione, percorso, oltre a quelle long-run già note |
| Regressione v3_V2 contro l'archivio G3 | **8/8 scenari identici** (`late` confrontato limitato a 20 cicli) |
| Deadline (nominali, V2) | valori peggiori D→route 32,5 ms, D→feedback 32,7 ms, D→completamento 53,9 ms; **0 violazioni, 0 slot saltati**, anche con la CPU dell'host al 58 % (8 processi concorrenti) |
| Pending-CANCEL, halt, restart, fail-closed | identici al gemello; halt pulito con certificato sigillato v3 e verifica offline superata; successore in 73–92 ms; guasti di route, feedback e completamento, `expiry` e `fills` (inventario residuo) rifiutano il successore |
| Crash | 8/8 tagli coerenti, witness identici fra v3 e v4 |
| Suite / 28 / 42 | 3854 test con i soli 8 problemi noti di pin OS; 28/28 EQUIVALENT; 42/42 identici |

**Attività concorrente dell'host.** Durante la campagna giravano anche test di altri branch: CPU media 13,6 %, p99 61 %, massima 66 %. È registrata per ogni run in `QUALIFICATION_SUMMARY.json` e nessun criterio di deadline ne è stato toccato.

## Limiti

- Fixture accelerate e offline; nessuna operazione live.
- Il profilo eredita da V1 il limite di una singola Q0: le sessioni oltre Q0 richiedono il Clock multi-epoch (branch `multi-epoch-clock`), da integrare solo dopo la sua qualifica.
- L3/L4 economici non eseguiti.
