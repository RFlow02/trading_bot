# Discovery Manager V1 — guida PowerShell

Eseguire dal checkout del branch `feat/discovery-manager-v1`. I comandi pubblici nelle sezioni 4 e 6 sono istruzioni per una futura esecuzione autorizzata: **non sono stati eseguiti durante la qualificazione offline**. Nessun comando crea consensi o abilita ordini.

## 1. Preparazione

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
$repo = (Get-Location).Path
$ev = 'C:\Users\flavi\Documents\Python\Progetti\stark_evidence\discovery_manager_v1'
New-Item -ItemType Directory -Path $ev -Force | Out-Null
git status -sb
& $py -E -s -B -m research.run_pair_selection --help
```

La configurazione `config\balanced_discovery_v1.example.json` dichiara 3×3 regioni, massimo due finestre, dieci osservazioni candidata-finestra e copertura registrata minima 0,5. Copiarla con un altro nome per variare questi criteri. `--live-candidate-count` determina i posti simultanei; `--prescreen-count` limita il pool finito delle alternative. Il budget delle osservazioni deve coprire almeno la prima coorte.

Il file `research\pair_selector_EXPLORATORY_UNVALIDATED_v1.json` rimane una configurazione esplorativa: la nuova Discovery non valida le sue soglie economiche.

## 2. Confronto riproducibile sullo snapshot conservato — offline

```powershell
$comparison = Join-Path $ev ('comparison_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
& $py -E -s -B -m research.compare_balanced_discovery `
  --snapshot docs\DISCOVERY_MANAGER_V1\evidence\source_snapshot.json `
  --config config\balanced_discovery_v1.example.json `
  --budget 5 --output $comparison
Get-Content (Join-Path $comparison 'MANIFEST.json')
```

La directory deve essere nuova. Contiene snapshot completo, confronto e hash. I risultati di selezione sono deterministici; tempi di calcolo e percorsi possono cambiare. Nessuna acquisizione, osservazione o qualifica strumenti.

## 3. Test e mutazioni — offline

```powershell
& $py -B -m unittest research.research_tests.test_balanced_discovery_v1 orchestration.orchestration_tests.test_balanced_discovery -v
& $py -B run_tests.py *> (Join-Path $ev 'full_suite.log')
$mutations = Join-Path $ev ('mutations_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
& $py -E -s -B -m research.qualify_discovery_mutations --output $mutations
```

Le mutazioni modificano una copia temporanea, mai il checkout. Atteso: baseline PASS e sei difetti KILLED. La suite completa include problemi storici del pin ambiente: confrontare le identità riportate in `evidence/qualification.json`, non accettare automaticamente un qualsiasi totale di errori. Sotto un sandbox che blocca anche il socket locale di asyncio i test asincroni non partono: non cambiare il codice per aggirare quel problema ambientale.

## 4. Nuovo prescreen pubblico — richiede autorizzazione, non eseguito qui

```powershell
& $py -E -s -B -m research.run_pair_selection `
  --selector-config research\pair_selector_EXPLORATORY_UNVALIDATED_v1.json `
  --discovery-policy BALANCED_DISCOVERY_V1 `
  --discovery-config config\balanced_discovery_v1.example.json `
  --prescreen-only `
  --output (Join-Path $ev 'balanced_prescreen.json')
```

Esegue solo le acquisizioni pubbliche del prescreen. Salva l'intero elenco, universo grezzo, ragioni di esclusione, componenti, allocazione e listing disponibile; non avvia warm-up o stream. La shortlist nell'allocazione è una proposta di budget, non un insieme già osservato. Il comportamento legacy si ottiene omettendo i due flag `--discovery-*`.

Per il flusso Controlled Discovery preesistente, questo JSON completo resta importabile da `research.discovery_manager`: il relativo ordine viene dalla policy registrata nel file. I contratti di piano, registrazione e cattura di quel manager non vengono riscritti.

## 5. Preparare una campagna Research — offline

Usare il dominio persistente appropriato, già inizializzato. Non crearne un altro per eludere quarantena, inventario o intent irrisolti. Il comando `status` è in sola lettura.

```powershell
$dom = Read-Host 'Percorso del dominio Research persistente da usare'
& $py -E -s -B -m research.run_session_orchestrator status `
  --domain $dom --reference-plan docs\LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json
$cfg = Join-Path $ev 'campaign_BALANCED_RESEARCH.json'
$prepare = @'
import json, sys
from pathlib import Path
from orchestration.contracts import ref
from orchestration.controller import validate_config
domain, output = sys.argv[1:]
value = dict(schema='STARK_ORCHESTRATOR_CONFIG_V1', campaign_id='balanced-research-v1',
    mode='RESEARCH', domain_root=str(Path(domain).resolve()),
    registry=ref('config/instrument_qualifications_v1.json'),
    reference_plan=ref('docs/LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json'),
    economic=dict(evaluator='FROZEN_BASELINE_NO_EDGE_CLAIM', policy='CONTROLLED_RESEARCH_ONLY'),
    activity=dict(min_samples=60, min_quotable_fraction=0.8),
    limits=dict(max_iterations=1, max_launches=1, max_consecutive_no_session=1,
        cooldown_ms=0, selection_ttl_ms=900000, max_authorization_wait_ms=600000,
        authorization_poll_ms=5000, child_timeout_s=5400, min_free_disk_bytes=20000000000),
    session={}, qualification_trial=None)
validate_config(value)
with open(output, 'x', encoding='utf-8') as stream:
    json.dump(value, stream, indent=2)
print('RESEARCH CONFIG VALID:', output)
'@
$prepare | & $py -E -s -B - $dom $cfg
```

Il file di configurazione deve essere nuovo. Questo passaggio calcola i riferimenti ai file attuali e valida la forma della configurazione: non qualifica il codice, lo strumento o una modalità pubblica. `qualification_trial=None` resta invariato. Il registro può rifiutare il codice modificato per differenza dei pin: non aggiornare gli hash per forzarlo.

## 6. Campagna Research pubblica — richiede autorizzazione, non eseguita qui

Il passaggio tramite Python evita l'ambiguità del quoting di un array JSON fra PowerShell 5.1 e 7.

```powershell
$run = @'
import json, sys
from research.run_session_orchestrator import main
research = ['--selector-config', 'research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json',
    '--discovery-policy', 'BALANCED_DISCOVERY_V1',
    '--discovery-config', 'config/balanced_discovery_v1.example.json',
    '--prescreen-count', '10', '--live-candidate-count', '5',
    '--duration-seconds', '180']
raise SystemExit(main(['run', '--config', sys.argv[1], '--research-argv', json.dumps(research)]))
'@
$run | & $py -E -s -B - $cfg
```

Massimo due finestre da tre minuti più warm-up, caricamenti e pulizia; massimo dieci osservazioni candidata-finestra. In RESEARCH l'orchestratore osserva e valuta, poi termina con NO_SESSION / RESEARCH_COMPLETE: non lancia una sessione Paper o Shadow. Non ci sono credenziali, ordini o liquidazioni.

Non dedurre la durata massima dal solo `180`: il runtime effettivo include gli owner del dato. Non estendere Health/Risk o il TTL per ammettere una candidata; una scadenza rimane un motivo di rifiuto.

## 7. Leggere gli esiti

```powershell
Get-ChildItem -LiteralPath (Join-Path $dom 'control\artifacts') -Filter '*-research_report-*.json'
Get-ChildItem -LiteralPath (Join-Path $dom 'control\artifacts') -Filter '*-selection-*.json'
Get-ChildItem -LiteralPath (Join-Path $dom 'control\artifacts') -Filter '*-decision-*.json'
Get-Content -LiteralPath (Join-Path $dom 'control\events.ndjson') -Tail 5
```

`research_report.payload.discovery` contiene audit dell'universo, ticker e metadata, allocazione completa, tutte le finestre e sostituzioni. `selection.payload.research_report_ref` collega il report al ranking e all'attività. `decision.payload.ordered_candidates` conserva ogni rifiuto, compreso listing UNKNOWN, registro, attività e qualità. I pin degli owner, i manifest dei dati precedenti e la strategia E3B-4 non vengono aggiornati da questi comandi.
