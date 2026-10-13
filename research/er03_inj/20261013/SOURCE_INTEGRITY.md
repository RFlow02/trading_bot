# Integrità e provenienza — ER03-INJ

HEAD locale `1e1b04faaa406108f4328207d449c9af7d01ffdb`, ramo master. Stato iniziale/finale: due file modificati (`pair_selection/selector_files/market_universe_updated.py`, `run_tests.py`) e `Claude outputs/D1_3_3C_RECOVERY_CLOCK_UNAPPLIED.patch` non tracciato; preservati. Nessun accesso remoto per questo studio.

754 voci verificate: manifest storici ER02/Audit03, consegne preflight/ER03, documentazione pubblicata, freeze ER03 (298 voci) e Audit04. Zero mismatch. Tre classi installate ccxt attestate dal contratto originale `inspect.getsource`, senza istanziare un exchange connesso. Runtime 3.14.7 (tags/v3.14.7:823f032, Aug  5 2026, 10:51:32) [MSC v.1944 64 bit (AMD64)].

| Sessione | Raw SHA256 | Decisioni INJ | Q0 |
|---|---|---:|---|
| ER02E, 0d8d9047968b43e4801d47be42712741 | `3904b10d3b2cd6692d33f45569b94e34f96d1f21f5670bcdf5ec3ca5bab30107` | 17898 | VALID, proprio pre/post verificato |
| ER03, e0692d72adc943b98bd72d297fc2c2fe | `3dc35b1c5519e7bebfd97647b9381832ce4f03bd8c358e7a94c874b742bfcbc7` | 17876 | VALID, proprio pre/post verificato |

Percorsi reali scoperti e verificati:

- ER02E: `C:\Users\flavi\Documents\Python\Progetti\stark_evidence\econ_research_02e\capture\capture.raw.jsonl`; clock_pre.ndjson e clock_post.json nella stessa directory.
- ER03: `C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee\outputs\economic_research_03_run_20261013_072000Z\capture\capture.raw.jsonl`; clock_pre.ndjson e clock_post.json nella stessa directory.

Sorgenti normative: `C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee\outputs\economic_code_audit_04/snapshot_adapter.py`, audit04_support.py, experiment.py; `C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee\outputs\economic_research_03_run_20261013_072000Z/runner.py` e analysis.py. Gli hash sono nei freeze originali, nelle verifiche integrity_checks.json e nel DIAGNOSTIC_FREEZE.json. Metodo originale conservato, input espliciti in namespace privati, osservazione passiva verificata con uguaglianza esatta.

La conservazione copre 22344 file preesistenti: inventario in preservation_before.json, verifica finale in preservation_after.json. GENERATED.sha256 sigilla gli artefatti nuovi. Un hash attuale verifica i byte contro manifest attestati, non crea retroattivamente una provenienza wire. Nessun dato riassunto sostituisce un raw.
