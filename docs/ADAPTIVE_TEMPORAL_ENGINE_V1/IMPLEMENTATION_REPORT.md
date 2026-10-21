# STARK — Adaptive Temporal Engine V1: implementazione e audit finale

Implementato un motore temporale indipendente dalla venue, con orizzonti ns arbitrari, configurazione immutabile/versionata, osservazioni causali e tre estimandi distinti. Integrato un adapter Research V2 esplicito; i nuovi profili restano research-only e non possono ereditare il ranking operativo o allargare Risk.

La causa della crescita di memoria era il batch: storico e risultati completi più copie dell'intero JSON. Il nuovo percorso CLI predefinito scrive progressivamente e usa un indice temporaneo su disco. Nei benchmark5k→80k eventi la RAM del processo resta circa30–32MB; il costo CPU medio resta circa0,76–0,80ms/evento fixed e1,12–1,18ms/evento adaptive, includendo tracemalloc. Il tempo totale e lo spazio necessario ai risultati crescono con i dati. Batch completo e builder nativo V2 rimangono bounded ma non a memoria piatta: la distinzione è esplicita, non una promessa globale.

## Baseline, branch e sorgenti

- Reference remoto verificato prima dei sorgenti: `fix/hyperliquid-research-root-causes-v1` @ `7f1be38c08433b6c34244f051de10ab81be0edec`.
- Branch dedicato: `feature/adaptive-temporal-engine-v1`. Master remoto/originale rimasto `07b461f5dd01c0ad3ec2fce58cf5fb81f32320fb`; nessun merge/force-push.
- Codice finale congelato: `09b8f68d179dabc8e4db3c24de8e87c70d95a9ca`; manifest `b29f30ad2b9915e249cb98af020e17ed2dd1994b96720ab3d09b69e4fc741a49` su456 sorgenti runtime.
- Checkout originale:1934 file e stato locale invariati, incluse le modifiche preesistenti. Il lavoro è in un checkout isolato.
- Python3.14.7,SQLite3.54.0; nessuna dipendenza aggiunta, nessuna installazione di SDK/coincurve. Core numerico con sola standard library.

## Milestone e commit

| Milestone | Stato | Evidenza |
|---|---|---|
| M0 PLAN | DONE | `a57e3da`, piano prima delle modifiche produttive; baseline FULL separata |
| M1 CONFIG | DONE | `9ac4610`, schema strict, payload/hash, domini separati, esempi |
| M2 ENGINE | DONE | `6bbc900`, fixed/first/adaptive, confini esatti, gap, disponibilità e causalità |
| M3 ADAPTER/V2 | DONE | `a61bd02`, opt-in piano, nuova shadow e veto qualifica, legacy invariato |
| M4 AUDIT/VALIDATE | DONE | `0320541`, bug riprodotti/corretti, capture, mutazioni, prima FULL4672 |
| M5 MEMORY | DONE | `8bfbb16`+`09b8f68`, streaming/indice temporaneo, memoria misurata e footer corretto |
| Qualifica scientifica/operativa dei nuovi estimandi | OPEN | nessun edge/indipendenza/missingness ignorabile dimostrati; nessuna promozione |
| Unificazione globale di ogni config Strategy/Risk/transport | PARTIAL per scelta di scope | ownership e residui inventariati; contratti qualificati preservati |

## Prove e risultati

FULL iniziale:4610 test,4607PASS,3SKIP. FULL finale:4683 test,4680PASS,3SKIP,288moduli,384.51s. **73 test aggiunti,0 rimossi; stessi tre skip;0 problemi di identità; nessun sorgente cambiato durante le suite.** Nessun vecchio test modificato per farlo passare.

Su11 finestre pubbliche conservate:678 outcome legacy senza differenze nei campi confrontati.184 confronti streaming/batch,5.085 risultati e relative policy uguali campo per campo.72 shadow delle nuove analisi restano INSUFFICIENT_OR_UNQUALIFIED. Sei mutazioni semantiche rilevate; oracle lineare indipendente su250 stream irregolari e40 suffix futuri per la policy causale.

Smoke nuovo preregistrato:12secondi,2strumenti,sola lettura pubblica,nessun errore di acquisizione,ricostruzione identica,ranking vuoto,nessun Paper/ordine. Source pin storico0320541/e01a5024... preservato; non viene spacciato per qualifica del successivo codice streaming. Nessuna campagna lunga.

Inventario: 1821 occorrenze numeriche in62file runtime, con consumer/linea/contesto e classiA–F; revisione manuale dei parametri comportamentali principali. I label automatici di triage non certificano la semantica di ogni literal.

## Matrice dei componenti

| Componente | Decisione | Risultato |
|---|---|---|
| Parser market data/identità/snapshot | REUSE | upstream autenticato, origine effettiva preservata |
| Legacy MEXC/HL replay e statistiche | REUSE | formule/default/contratti non sostituiti |
| Config temporale | ADD | typed/frozen/versioned/hash e limiti espliciti |
| Multi-horizon/cadence/join | ADD | core comune exchange-neutral con stessa costruzione risultato |
| Input Research V2 | ADAPT | adapter e shadow separata, famiglia side×H |
| CLI offline | ADD | streaming default, batch esplicito per compatibilità |
| Storico temporale grandi stream | ADD | indice SQLite effimero con cache/batch bounded |
| Ranking operativo nuovi estimandi | UNKNOWN/OPEN | veto fino a qualifica distinta; nessun fallback V1 |
| U1/Risk/OMS/Accounting/Journal/Recovery | REUSE | nessun cambio produttivo in questi owner |
| Receipt/source pin storici | REUSE come evidenza storica | byte preservati; non autorizzano il nuovo source manifest |

## Audit finale e correzioni

Corretti rollback di disponibilità nello stimatore, latenza storica sopravvissuta al reset per silenzio, rifiuto numerico fuori scala, validazione scientifica di campagne/campioni, gestione di finestre vuote, letture CLI non bounded e versione footer non controllata. Prevenuti con test: look-ahead da processing tardivo, join oltre gap, confini del lag e promozione di profili non qualificati. Dettagli con gravità, linee, impatto, riproduzione e prove RED/GREEN in `FINAL_AUDIT.md`.

## Piano incrementale successivo e criteri

1. Congelare estimando, universo, durata, regimi reali, policy di missingness e risorse prima di un campione indipendente. Accettazione: plan/source/config verificabili e tutte le finestre contabilizzate.
2. Ripetere le analisi per orizzonte/lag/side/regime; distinguere l'effetto dell'osservabilità da quello economico. Accettazione: soglie dichiarate soddisfatte senza rimozione di finestre/censura nascosta o fitting retroattivo.
3. Se necessario, progettare una qualifica operativa separata. Accettazione: nessun nuovo permesso Risk, normalizzazione/esposizione maker-only e recovery qualificati, source/receipt esatti. Non basta aumentare il numero di markout.
4. Per ulteriori consumatori grandi, usare il sink iterativo e non collezionare risultati. Un eventuale nuovo formato statistico V2 operativo richiede qualifica propria; non viene sostituito incidentalmente in questo branch.

## Regressioni e rollback

I rischi principali erano clock-domain errati, cadenza futura, mixing estimandi, join su gap, memory retention e riuso di receipt. Le prove coprono queste condizioni; non costituiscono validità economica. Rollback: utilizzare piani senza temporal_config con sorgente/receipt corrispondenti, oppure revert ordinato dei commit di questa feature dopo review. Per il CLI, `--batch` mantiene il formato completo precedente del nuovo motore a costo di RAM; non è una cura per grandi dataset. Non cancellare registrazioni/journal/inventario, non resettare bilanci, non riaprire domini Recovery per evitare uno storico.

## Documenti e riproduzione

- [Causa memoria e fix misurato](MEMORY_ROOT_CAUSE_AND_FIX.md)
- [Piano e amendment](ADAPTIVE_TEMPORAL_ENGINE_PLAN.md)
- [Architettura/configurazione](CONFIGURATION_ARCHITECTURE.md)
- [Inventario hardcoded](HARDCODED_PARAMETER_INVENTORY.md)
- [Audit finale](FINAL_AUDIT.md)
- [Confronto estimandi](FIXED_VS_ADAPTIVE_REPORT.md)
- [Test e comandi](TEST_EVIDENCE.md)
- [Utilizzo](USAGE.md)
- [Limiti e decisioni umane](REMAINING_LIMITATIONS.md)

I file in `EVIDENCE/` conservano manifest, suite/identità/log, capture/readout pubblico, confronti/trace, misure e RED/GREEN. L'artifact manifest e il verificatore permettono di controllarne consistenza. Nessuna dichiarazione production-ready, nessun wallet/firma/chiave/endpoint privato/ordine, nessun merge automatico. Decisioni aperte: qualifica indipendente, budget di acquisizione lunga, rischio/lag accettabili e approvazione di una futura release operativa.
