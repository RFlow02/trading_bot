# STARK Session Orchestrator — guida operativa

Per te, operatore. Ogni comando è stato verificato sul codice di master (baseline 0e294d5) in Windows PowerShell 5.1.
Regola d'oro: **nessun comando di questa guida va su MEXC, tranne quelli marcati 🔴, che richiedono la tua
autorizzazione esplicita prima di eseguirli.**

## 0. Le tre categorie

| | Cosa | Stato |
|---|---|---|
| ✅ | Workflow offline completo (selector reale, decisione, piano, Paper Fixture con owner nativi, HALT, verifica, riconciliazione, nuova decisione); NO_SESSION; quarantena; blocco per inventario; carry A1 e rotazione B1 in fixture; consenso one-shot | **qualificato offline**: suite 4098 test, mutazioni 36/36, differenziale legacy identico |
| 🟡 | Ricerca pubblica orchestrata, Shadow pubblica orchestrata, Paper pubblica orchestrata (ETH) | **implementato, mai eseguito live**; il registro di produzione non le qualifica: serve un trial di qualificazione one-shot dichiarato da te |
| ⛔ | Consenso multi-symbol (C) e contratto di successione A1/B1 in modalità pubblica | **bloccati dai gate di rilascio** `ORCHESTRATED_CONSENT_RELEASED = False` e `SUCCESSION_CONTRACT_RELEASED = False` in `research/run_mexc_supervised_paper.py` |

## 1. Come funziona (il ciclo)

```
Pair Selector ─► Ranking ─► Eligibility ─► Decisione ─► Session Planner ─► Preflight ─► Supervisor
                                                                                           │
      ┌────────────────────────────────────────────────────────────────────────────────────┘
      ▼
 Paper/Shadow (processo figlio, owner nativi) ─► HALT ─► Recovery (certificato) ─► Verifica indipendente
      ─► Portfolio Reconciliation ─► Cooldown ─► nuova selezione (o STOPPED / QUARANTINED / BLOCKED_INVENTORY)
```

| Passo | Chi lo fa | Cosa succede |
|---|---|---|
| **Pair Selector** | `research.run_pair_selection` (ricerca pubblica) o finestre sintetiche (offline) | osserva le coppie, costruisce i profili, `select_pairs` assegna rank e score **relativi alla coorte** (non profitto) |
| **Ranking** | selector | ordine `(rank, symbol)`; i rank non vengono ricalcolati dopo |
| **Eligibility** | `orchestration/decision.py` | 6 gruppi di gate per candidato: ranking, qualità dati (freschezza, completezza), tecnico (registro strumenti), **attività** (frazione del tempo in cui i limiti di freschezza congelati sarebbero soddisfatti, con la policy **dello strumento**), economico (valutatore sostituibile, oggi "nessun edge"), operativo (successione, budget, consenso). UNKNOWN non passa mai |
| **Decisione** | idem | il primo candidato con tutti i gate PASS; altrimenti **NO_SESSION** con il motivo di ogni candidato |
| **Session Planner** | `orchestration/planner.py` | piano immutabile, hashato: strumento, dominio, saldi iniziali verificati del predecessore (mai reset) |
| **Preflight** | `controller._preflight` | piano non alterato, decisione non scaduta, nessun intent irrisolto, disco, predecessore invariato, stop non richiesto. Il preflight nativo (runtime, consenso, Q0, metadata, readiness) resta nel runner |
| **Supervisor** | `orchestration/supervisor.py` | scrive lo **start intent** (create-exclusive, fsync) **prima** del processo figlio; un solo figlio per chiave; timeout → quarantena |
| **Paper/Shadow** | figlio: `orchestration.fixture_child` (offline) o `research.run_mexc_supervised_paper` (pubblico) | owner nativi: Clock, Health, Risk, Quote, OMS, Paper, Accounting, Recovery |
| **HALT** | Recovery | CLEAN (flat), oppure `CLEAN_WITH_INVENTORY` (solo con contratto, offline), oppure quarantena |
| **Recovery** | `fresh_session` | certificato sigillato; il successore verrà ammesso solo se Recovery lo accetta |
| **Verifica** | `orchestration/results.py` | replay completo dell'halt e verificatore streaming dell'evidenza rieseguiti dal padre |
| **Portfolio Reconciliation** | `orchestration/portfolio.py` | catena dei saldi: Δcassa + Δcosto dell'inventario = ΔP&L realizzato, esatto; stato READY / READY_WITH_INVENTORY / BLOCKED_* |
| **Nuova selezione** | controller | dopo il cooldown, una decisione nuova con dati freschi; mai riuso del vincitore |

Stati che richiedono te: **QUARANTINED** (lancio interrotto, artefatto alterato, verdetto non verificabile) e
**BLOCKED_INVENTORY** (base residua). Non si sbloccano da soli e non si aggirano con un dominio nuovo.

## 2. Preparazione (ogni sessione di lavoro in PowerShell)

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
Set-Location 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$ev = 'C:\Users\flavi\Documents\Python\Progetti\stark_evidence'
```

Tutti i comandi seguenti assumono queste tre variabili e la cartella del repository come directory corrente.

## 3. ✅ Verificare lo stato del repository (nessuna rete)

```powershell
git status -sb
git log --oneline -3
& $py -E -s -B -c "from research.run_mexc_supervised_paper import ORCHESTRATED_CONSENT_RELEASED as C, SUCCESSION_CONTRACT_RELEASED as S; print('gates', C, S)"
& $py -E -s -B -c "from orchestration.instrument_registry import InstrumentRegistry as R; r=R.load('config/instrument_qualifications_v1.json'); [print(m, r.resolve('ETH/USDT', m, now_utc='2026-10-18T00:00:00Z')['status']) for m in ('PAPER_FIXTURE','RESEARCH','SHADOW','PAPER')]"
& $py -E -s -B -c "from recovery.recovery_files.runtime_attestation import attest_runtime; a=attest_runtime(); print(a['status'], a['manifest_sha256'])"
```

Cosa deve risultare:
- `master...origin/master`; le tue modifiche locali (`run_tests.py`, `market_universe_updated.py`) restano come prima;
- `gates False False`;
- ETH: `PAPER_FIXTURE QUALIFIED`, `RESEARCH`, `SHADOW` e `PAPER` `REFUSED`;
- `QUALIFIED_RUNTIME <sha>`: lo SHA del runtime serve per i consensi.

Se il registro dice `REFUSED` per PAPER_FIXTURE, i sorgenti sono cambiati dopo la qualificazione
(`CODE_COMPATIBILITY_DIFFERS`): va riqualificato, non forzato.

Suite completa (circa 18 minuti):

```powershell
$env:PYTHONHASHSEED = '0'; & $py -B -s run_tests.py *> "$ev\suite_$(Get-Date -Format yyyyMMdd_HHmm).log"
```

Risultato atteso: gli stessi 8 problemi storici ("environment differs from frozen pin"), nient'altro.

## 4. ✅ Demo offline completa (nessuna rete)

```powershell
& $py -E -s -B -m orchestration.offline_demo --output "$ev\demo_$(Get-Date -Format yyyyMMdd_HHmm)" --cycles 60
```

- **Cosa fa**: campagna A con tre iterazioni:
  1. AAA è rank 1 ma non è nel registro, quindi viene scelto ETH; sessione → CLEAN → verifica → riconciliazione;
  2. nuova decisione, di nuovo ETH (successione stretta verificata da Recovery); BBB rifiutato per inattività;
  3. tutto inattivo → NO_SESSION.

  Poi campagna B: sessione con inventario residuo → BLOCKED_INVENTORY; il riavvio si ferma al boot.
- **Risultato atteso** (ultima riga, circa 30 s):
  `{"A": [["LAUNCHED","ETH/USDT","VERIFIED_CLEAN"], ["LAUNCHED","ETH/USDT","VERIFIED_CLEAN"], ["NO_SESSION",null,null], "MAX_ITERATIONS"], "B": [["LAUNCHED","VERIFIED_NOT_CLEAN"], "BLOCKED_INVENTORY", "DOMAIN_HELD_BLOCKED_INVENTORY"], ...}`
- **File**: `DEMO_REPORT.json`, più due domini completi (`domain-A`, `domain-B`) da ispezionare come nella sezione 9.

## 5. ✅ Inizializzare un dominio (una volta sola; nessuna rete)

```powershell
$dom = 'C:\Users\flavi\Documents\Python\Progetti\stark_domains\eth-main'
& $py -E -s -B -m research.run_session_orchestrator init --domain $dom --domain-id eth-main --consent-registry 'C:\Users\flavi\Documents\Python\Progetti\stark_consent_registry'
```

- Crea `DOMAIN.json`, `control\` (lease, log degli eventi, start-intents, results, artifacts, consent-inbox), `recovery\` (dominio nativo di Recovery) ed `evidence\`.
- La cartella deve essere nuova o vuota e stare fuori dal repository.
- **Un dominio è una storia**: non crearne uno nuovo per aggirare una quarantena o un inventario.

## 6. ✅ Stato e portafoglio (sola lettura; nessuna rete)

```powershell
& $py -E -s -B -m research.run_session_orchestrator status --domain $dom --reference-plan docs\LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json
```

Mostra:
- `state`: ultimo stato del lifecycle;
- `counters`: eventi e lanci;
- `unresolved_intents`: deve essere `[]`;
- `portfolio.status`: EMPTY, READY, READY_WITH_INVENTORY, BLOCKED_RESIDUAL_INVENTORY, BLOCKED_UNRESOLVED o BLOCKED_INCONSISTENT;
- per ogni sessione: saldi iniziali e finali e riconciliazione.

Fallisce con `held by another orchestrator` se una campagna è in corso: è la lease che lo impedisce.

## 7. Configurare le campagne (nessuna rete)

Lo stesso comando crea e valida la configurazione per RESEARCH, SHADOW o PAPER. Gli hash del registro e del piano di
riferimento sono calcolati sui file attuali; se cambiano i file, rigenera la configurazione.

```powershell
$mode = 'RESEARCH'   # oppure 'SHADOW' o 'PAPER'
$cfg = "$ev\campaign_$mode.json"
& $py -E -s -B -c "
import json, sys
from orchestration.contracts import ref
from orchestration.controller import validate_config
mode, domain, out = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = dict(schema='STARK_ORCHESTRATOR_CONFIG_V1', campaign_id=mode.lower() + '-001', mode=mode, domain_root=domain,
    registry=ref('config/instrument_qualifications_v1.json'), reference_plan=ref('docs/LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json'),
    economic=dict(evaluator='FROZEN_BASELINE_NO_EDGE_CLAIM', policy='CONTROLLED_RESEARCH_ONLY'),
    activity=dict(min_samples=60, min_quotable_fraction=0.8),
    limits=dict(max_iterations=1, max_launches=1, max_consecutive_no_session=1, cooldown_ms=0, selection_ttl_ms=900000,
                max_authorization_wait_ms=600000, authorization_poll_ms=5000, child_timeout_s=5400, min_free_disk_bytes=20000000000),
    session={} if mode == 'RESEARCH' else dict(hours=1), qualification_trial=None)
validate_config(cfg)
open(out, 'w', encoding='utf-8').write(json.dumps(cfg, indent=1))
print('valid', mode, out)
" $mode $dom $cfg
```

Deve stampare `valid <MODE> <file>`. Note sulla configurazione:
- `activity` è il **minimo di campagna**; ogni strumento usa anche la propria policy del registro (ETH: 60
  campioni, 0,8); uno strumento senza policy propria non è idoneo;
- `qualification_trial: null` significa nessun lancio pubblico possibile: SHADOW e PAPER produrranno NO_SESSION,
  con motivo "non qualificato";
- `succession_extension` e `campaign_loss` sono opzionali; l'estensione è rifiutata in modalità pubblica dal gate.

## 8. 🔴 Campagne pubbliche (solo dopo la tua autorizzazione esplicita)

### 8.1 Research (osservazione pubblica, nessun ordine, nessuna sessione)

```powershell
$researchArgv = '[\"--selector-config\", \"research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json\", \"--duration-seconds\", \"600\", \"--live-candidate-count\", \"5\"]'
& $py -E -s -B -m research.run_session_orchestrator run --config "$ev\campaign_RESEARCH.json" --research-argv $researchArgv
```

- **Cosa fa**: prescreen pubblico, osservazione dei candidati (10 minuti), ranking, attività per coppia, decisione.
  In RESEARCH non parte mai una sessione: l'esito registrato è NO_SESSION / RESEARCH_COMPLETE.
- **File**: in `$dom\control\artifacts\` si trovano `*-selection-*.json` (ranking e attività) e
  `*-decision-*.json` (motivi per candidato); in `$dom\control\events.ndjson` il lifecycle.
- **Autorizzazione**: accesso pubblico a MEXC (nessuna credenziale). Il registro marca ancora
  RESEARCH_OBSERVATION come non qualificato, quindi i candidati risultano `technical:..._NOT_QUALIFIED`; il
  ranking e l'attività restano visibili.

### 8.2 Shadow (pubblica, esecuzione disabilitata)

Il registro non qualifica CAUSAL_SHADOW. Per la **prima** prova serve un trial one-shot dichiarato da te nella
configurazione; prerequisito è PAPER_FIXTURE qualificato, e lo è. Prepara il trial così:

```powershell
& $py -E -s -B -c "
import json, sys
p = sys.argv[1]; c = json.load(open(p, encoding='utf-8'))
c['qualification_trial'] = dict(trial_id='eth-shadow-001', instrument='ETH/USDT', capability='CAUSAL_SHADOW',
                                max_launches=1, operator='Flavio', reason='first public orchestrated shadow')
json.dump(c, open(p, 'w', encoding='utf-8'), indent=1); print('trial set')
" "$ev\campaign_SHADOW.json"
```

Poi, solo con la tua autorizzazione, lo stesso comando `run` della sezione 8.1 con `campaign_SHADOW.json`.
- **Cosa fa**: se ETH supera tutti i gate, lancia il runner pubblico execution-disabled con il piano orchestrato
  (dominio persistente, Q0, readiness, nessun ordine). Dura circa 5–7 minuti: senza cicli non ci sono rinnovi
  del Clock.
- **Esito atteso**: `DISABLED_Q0_WINDOW_COMPLETE`, certificato CLEAN nel dominio, report in
  `control\artifacts\*-session_qualification-*.json`.
- Il trial vale **un solo lancio**; dopo, la capability resta non qualificata finché tu non aggiorni il registro
  con le prove.

### 8.3 Paper simulata con consenso

Prerequisiti: CAUSAL_SHADOW qualificato nel registro (dopo la sezione 8.2) e un trial `PUBLIC_PAPER`. Solo ETH: il
consenso multi-symbol è bloccato dal gate.
1. Avvia la campagna PAPER (sezione 8.1 con `campaign_PAPER.json`): l'orchestratore pianifica e va in
   **WAIT_AUTHORIZATION**. Lo SHA del piano è nell'evento `PLAN_PUBLISHED` di `$dom\control\events.ndjson` e nel
   file `$dom\evidence\<launch-key>.plan.json`.
2. Scrivi tu il consenso (statement esatto del runner, piano e runtime esatti) in
   `$dom\control\consent-inbox\<plan_sha256>.json`:

```powershell
$planSha = '<sha256 del piano>'
& $py -E -s -B -c "
import json, os, sys, time
from recovery.recovery_files.supervised_trial import CONSENT_STATEMENT
from recovery.recovery_files.runtime_attestation import attest_runtime
plan_sha, inbox = sys.argv[1], sys.argv[2]
consent = dict(statement=CONSENT_STATEMENT, execution='PAPER_SIMULATED_ONLY', plan_sha256=plan_sha,
               runtime_manifest_sha256=attest_runtime()['manifest_sha256'],
               not_after_wall_ms=time.time_ns() // 1_000_000 + 2 * 3600 * 1000, operator='Flavio')
open(os.path.join(inbox, plan_sha + '.json'), 'w', encoding='utf-8').write(json.dumps(consent, indent=1)); print('consent written')
" $planSha "$dom\control\consent-inbox"
```

- Il runner verifica il consenso e lo **consuma una sola volta** nel registro prima di qualsiasi effetto; una
  copia o un riuso vengono rifiutati.
- Senza consenso entro `max_authorization_wait_ms`: NO_SESSION; il piano decade e nulla viene consumato.
- L'orchestratore non crea mai consensi.

## 9. Fermare una campagna

```powershell
New-Item -ItemType File -Path "$dom\control\STOP" -Force | Out-Null
```

- Ai confini di stato la campagna va in **STOPPED**.
- Una sessione pubblica multi-epoch in corso esegue il drain posseduto (chiude le aperture, attende gli effetti,
  halt). Nessun ordine viene annullato dall'esterno e niente viene liquidato.
- Togli il file (`Remove-Item "$dom\control\STOP"`) prima della campagna successiva.
- Il fixture offline non ha un canale di stop: le sue sessioni sono brevi e finite.

## 10. Dove leggere report, manifest, risultati e log

| File | Contenuto |
|---|---|
| `$dom\control\events.ndjson` | lifecycle concatenato per hash: ogni stato, motivo e riferimento |
| `$dom\control\artifacts\*-selection-*.json` | coorte, risultati del selector, attività per coppia |
| `$dom\control\artifacts\*-decision-*.json` | gate e motivi per ogni candidato, candidato scelto o NO_SESSION |
| `$dom\control\artifacts\*-session_qualification-*.json` | verdetto tecnico, evidenza, riconciliazione, stato economico |
| `$dom\control\start-intents\*.json` e `results\*.json` | ogni lancio (argv, piano) e il suo esito; un intent senza risultato significa quarantena |
| `$dom\evidence\<launch-key>.plan.json` | piano esatto lanciato |
| `$dom\evidence\<launch-key>.child.log` | output del processo figlio |
| `$dom\evidence\<plan>-g<n>\summary.json` | sintesi del runner: stop, halt, evidenza, rinnovi, metriche |
| `$dom\recovery\session-*\` | journal nativo e certificato: `clean_halt.json`, `inventory_halt.json` o `quarantine.json` |
| `docs\STARK_SESSION_ORCHESTRATOR\07_CONSOLIDATED_REPORT.md` | stato della qualificazione e decisioni aperte |

Lettura rapida degli ultimi eventi:

```powershell
Get-Content "$dom\control\events.ndjson" -Tail 5 | ForEach-Object { $e = $_ | ConvertFrom-Json; "{0} {1} -> {2} {3}" -f $e.sequence, $e.from_state, $e.to_state, ($e.reason_codes -join ',') }
```

## 11. Limiti da ricordare

- **Nessuna qualificazione live**: RESEARCH, SHADOW e PAPER orchestrati non sono mai stati eseguiti su MEXC.
- **Attività**: sulle catture disponibili solo ETH supera i limiti di freschezza congelati; per le altre coppie
  l'esito corretto è NO_SESSION.
- **Inventario**: con il backend rilasciato, una sessione che lascia base porta il dominio in
  BLOCKED_INVENTORY. Il carry A1 è disponibile solo offline, finché non apri il gate.
- **Budget di perdita**: richiede un mark fresco dello strumento con inventario, osservato nella rivalutazione.
- **Lease** locale e cooperativa; la perdita di alimentazione non è qualificata.
