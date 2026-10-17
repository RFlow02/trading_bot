# STARK Session Orchestrator — report consolidato

Branch `feat/session-orchestrator` (non unito a master). Data: 17 ottobre 2026.
Stato: **implementato e verificato offline; estensioni di successione opt-in solo offline; nessuna
qualificazione live; nessuna autorizzazione**. Nessuna chiamata MEXC, nessun ordine, nessuna liquidazione.

Documenti di dettaglio: 04 (implementazione e qualificazione del nucleo), 05 (runbook), 06 (proposta delle
decisioni); questo documento li consolida e li aggiorna.

## 1. Cosa fa oggi l'orchestratore

| Capacità | Stato |
|---|---|
| Discovery e Pair Selector (selector reale), ranking, eligibility a gruppi separati, NO_SESSION motivata | implementato, testato offline |
| Multi-symbol nel percorso causale (`Instrument` iniettato, ETH predefinito, legacy identico) | implementato; strumento sintetico AAA/USDT end-to-end offline |
| Registro strumenti deny-by-default, capability per modalità legate ai sorgenti, trial one-shot | implementato; produzione: solo ETH, solo PAPER_FIXTURE |
| Gate di attività contro i limiti di freschezza congelati, **policy per strumento** (nessuna soglia ereditata) | implementato |
| Valutatore economico sostituibile (baseline senza edge) | implementato; strategia economica invariata |
| Dominio persistente, log concatenato, intent at-most-once, quarantena, integrità degli artefatti | implementato, mutazioni 22/22 sul nucleo |
| Piano, supervisione del figlio, verifica indipendente, riconciliazione esatta dell'Accounting | implementato |
| Attesa del consenso Paper (mai generato), consenso legacy solo ETH | implementato |
| **A1 inventory carry nativo** (`CLEAN_WITH_INVENTORY`, certificato v5) | implementato in Recovery **opt-in, solo offline** |
| **B1 rotazione da flat** (`FLAT_USDT_REBIND`) | implementato in Recovery **opt-in, solo offline** |
| **C consenso multi-symbol** (`STARK_ORCHESTRATED_CONSENT_V1`) | **collegato** al runner (`authorize_execution`, stesso registro one-shot) e al controller; dietro il gate `ORCHESTRATED_CONSENT_RELEASED = False` |
| **D budget di perdita** su equity mark-to-market (best bid fresco, età massima dichiarata) | implementato; se l'inventario non ha un mark fresco, nessun nuovo avvio; esaurito → STOPPED |

## 2. Estensioni A1 e B1: come funzionano

- Opt-in tramite la chiave GENESIS `succession_contract` = `{version 1, inventory_carry, flat_usdt_rebind}`,
  solo multi-epoch. Senza la chiave: GENESIS, certificati e regole byte-identici al rilascio.
- **CLEAN_WITH_INVENTORY** è un esito terminale distinto, mai CLEAN:
  - file `inventory_halt.json` (certificato v5): stesso sigillo e witness del v4 più `inventory_witness`
    (Accounting, latch, `paper_failed`, contratto);
  - richiede ordini terminali, nessun evento Paper pendente, Paper non fallito (controllato prima di
    qualsiasi quarantena), latch NORMAL, almeno un ciclo, journal sigillato;
  - un successore senza contratto lo rifiuta, quindi il dominio resta bloccato con il backend rilasciato.
- **Carry**: il successore sulla stessa coppia parte dall'Accounting esatto del witness. Il preflight accetta
  la base del GENESIS come "non un effetto"; Risk calcola già l'equity iniziale con il mark (nessuna modifica
  a Risk).
- **Rebind**: dopo un predecessore CLEAN flat, un'altra coppia USDT con cassa, P&L e fee identici; cambia solo
  il simbolo.
- Ogni collegamento storico viene giudicato con il contratto dichiarato nel GENESIS del successore;
  Recovery decide (`_verify_previous`), l'orchestratore chiede in sola lettura (`inspect_successor`).
- **`paper_failed: true`** nel caso HALT_NOT_CLEAN: è un artefatto della quarantena, che chiama
  `paper.invalidate_run()` prima di fotografare il marker. Non è un'incoerenza contabile. Nel nuovo esito il
  flag viene letto prima di qualsiasi quarantena; un Paper davvero fallito rifiuta il carry (test unitario).
- Integrazione completa: il piano orchestrato pubblico porta `domain_id` e un eventuale `succession_contract`.
  Il runner lo passa a Recovery; planner e controller lo dichiarano.
- **Attivazione pubblica disabilitata** da due gate di rilascio nel runner:
  - `SUCCESSION_CONTRACT_RELEASED = False` e `ORCHESTRATED_CONSENT_RELEASED = False` rifiutano il lancio prima
    di qualsiasi consenso, directory o rete;
  - il controller applica gli stessi gate.
  Metterli a `True` è la tua decisione di rilascio.
- Con un contratto, la prima sessione di un dominio deve partire flat: nessun inventario senza un
  predecessore certificato.

## 3. Verifiche eseguite

| Prova | Esito |
|---|---|
| Suite completa sul nucleo (commit 8efe998) | 4081 test; un solo ID nuovo, causato da me (il runner legacy passava `instrument` al driver), **corretto** nel codice (kwargs legacy invariati); gli altri problemi sono gli 8 storici |
| Mutazioni del nucleo dell'orchestratore | 22/22 rilevate |
| Differenziale dei journal ETH legacy master contro branch | identici senza segmenti (flat, churn, fills); con segmenti variano anche fra due run di master |
| Test nativi del contratto di successione (7) | OK: carry eseguito end-to-end con owner reali e ricertificato; rifiuti per ogni campo; certificato alterato, mancante o duplicato rifiutato; rebind ETH→AAA→ETH; regola del Paper fallito |
| Test dell'orchestratore (43 + estensioni) | vedi §3.1 |
| Suite completa dopo le estensioni | vedi §3.1 |

### 3.1 Stato all'ultimo commit

Commit fa30376 (A1, B1 e C integrati dietro i gate di rilascio):

| Prova | Esito |
|---|---|
| Suite completa | **4098 test**; `IDENTICAL_HISTORICAL_PROBLEMS` rispetto al baseline (gli stessi 8 problemi storici "environment differs from frozen pin"), nessun ID nuovo o mancante |
| Mutazioni (`orchestration/mutations.py`) | **36/36 rilevate**, 0 sopravvissute, 0 rilevazioni non valide: 22 sul nucleo dell'orchestratore e 14 dedicate ad A1, B1, C e D |
| Differenziale dei journal ETH legacy, master e2b0702 contro fa30376 | **identici** per flat, churn e fills senza segmenti; evidenza QUALIFIED_EVIDENCE e replay FINAL_REPLAY_VERIFIED. Con segmenti il digest varia anche fra due run di master |
| Test nativi del contratto, gate di rilascio, crash test | verdi (inclusi nella suite) |

Evidenze: `stark_evidence/orchestrator_20261017/` (QUALIFY_fa30376.log, mutations_fa30376/, full_suite_fa30376.log,
SUITE_COMPARISON_fa30376.json, differential_fa30376.json).

## 4. Cosa resta da decidere o da qualificare

1. **Rilascio pubblico di A1, B1 e C**: sono integrati e qualificati offline (§3.1), con crash test e 14 mutanti
   dedicati. Mancano la qualificazione sul feed reale e la tua decisione di mettere a `True` i due gate di rilascio.
2. *(chiuso)* Il consenso orchestrato è collegato al runner, dietro il suo gate.
3. **Qualificazione live**, in sequenza, ciascuna con la tua autorizzazione: Research orchestrata, Shadow ETH,
   Paper ETH con consenso, una seconda coppia che superi il gate di attività con una policy propria.
4. **Mark per il budget di perdita durante il cooldown**: oggi il mark viene dalla rivalutazione; se il
   simbolo con inventario non è nella coorte osservata, nessun nuovo avvio. Una garanzia più forte richiede
   un'osservazione dedicata dello strumento con inventario.
5. **Strategia di gestione dell'inventario** (ex A2): resta fuori, come hai chiesto, fino alla ricerca su fill,
   markout e adverse selection.
6. **Portafoglio multi-asset**: B1 ruota solo da flat; con inventario aperto la rotazione è rifiutata
   (`INVENTORY_OPEN_NO_ROTATION`).
