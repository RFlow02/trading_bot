# STARK — Infrastructure Audit / Hyperliquid Spot Readiness

Audit diagnostico del **19 ottobre 2026**, pubblicato su un branch dedicato. Baseline:
[`9dcc77d3777784d240b1c481b1817c9f5c64120f`](https://github.com/RFlow02/trading_bot/tree/9dcc77d3777784d240b1c481b1817c9f5c64120f).

**[Leggi il report completo](REPORT.md).** Integrazione fattibile per incrementi modulari;
nessuna qualifica per trading reale Hyperliquid e nessuna autorizzazione operativa.

- 18 finding: 12 HIGH, 4 MEDIUM, 2 LOW; nessun CRITICAL dimostrato.
- Evidenza combinata dei test: 4.386 pass e 3 skip su 4.389 ID, tramite FULL e rerun mirato.
  Il report raw FULL conserva FAIL per tre errori dell’harness poi risolti; non è stato riscritto.
- 78 test mirati passano per ciascuno degli hash seed 0 e 12345.
- Nessun codice produttivo, test, configurazione operativa o dipendenza modificati.

## Contenuto

| Documento / evidenza | Scopo |
|---|---|
| [REPORT.md](REPORT.md) | Inventario, dependency map, matrice REUSE/ADAPT/REPLACE/ADD/UNKNOWN, finding con linee, piano, rollback e decisioni umane |
| [SOURCE_INVENTORY.md](SOURCE_INVENTORY.md) | Inventario di tutti i 727 sorgenti Python tracciati |
| [DOCUMENT_INDEX.md](DOCUMENT_INDEX.md) | Indice dei 383 documenti Markdown |
| [Evidenza dei test](evidence/TEST_EVIDENCE.md) | Esiti, ID, skip e rerun |
| [Sonde sull’adapter](evidence/offline_probes.json) | Risultati sintetici e hash dei sorgenti CCXT installati |
| [Runtime](evidence/runtime_evidence.json) | Python 3.14.7, SQLite 3.54.0 e CCXT 4.5.78 osservati |
| [Manifest originale](evidence/AUDIT_MANIFEST.json) | Hash delle evidenze originali preservate |
| [Manifest della pubblicazione](PACKAGE_MANIFEST.json) | Hash dei file pubblicati e provenance |

## Provenienza e riproduzione

La copia auditata includeva una modifica locale esclusivamente di whitespace finale in
`market_universe_updated.py`; la patch è conservata come evidenza, **non applicata al branch**.
I riferimenti ai sorgenti STARK restano fissati alla baseline. I file CCXT esaminati sono
copiati integralmente come `.py.txt` sotto `evidence/installed_ccxt_4_5_78/`, con la licenza MIT:
sono materiale di riferimento, non moduli importati o dipendenze vendorizzate del bot.

`evidence/` conserva gli artefatti originali byte per byte, inclusi percorsi locali e traceback.
Per la lettura su GitHub usare i documenti principali, i cui link sono stati resi portabili.
Gli script diagnostici originali documentano l’harness usato: richiedono il checkout/snapshot e
il runtime Windows dichiarati; non sono un nuovo comando operativo supportato dal progetto.
Non copiare `sitecustomize.py` nel runtime o nel codice del bot.

Non sono inclusi snapshot duplicati del repository, runtime, file temporanei, credenziali o
catture di mercato. Nessun wallet creato, chiave generata, firma prodotta o ordine inviato.
La pubblicazione non autorizza le fasi implementative proposte nel report.
