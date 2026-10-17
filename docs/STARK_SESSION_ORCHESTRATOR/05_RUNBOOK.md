# STARK Session Orchestrator — runbook

Runtime: `<STARK_RUNTIME>\python.exe` = `stark_runtime/py3.14.7-sqlite3.54.0`, sempre con `-E -s -B`.
Ogni percorso di dominio ed evidenza sta fuori dal repository.

## Offline (nessuna rete)

```
<STARK_RUNTIME>\python.exe -E -s -B -m orchestration.offline_demo --output <NEW_DIR> --cycles 120
```

Selector → ranking → decisione → piano → Paper Fixture → HALT → verifica → riconciliazione → nuova decisione,
più NO_SESSION e blocco per inventario. Report: `<NEW_DIR>/DEMO_REPORT.json`.

## Dominio (una volta sola, operatore)

```
<STARK_RUNTIME>\python.exe -E -s -B -m research.run_session_orchestrator init --domain <DOMAIN> --domain-id <ID> --consent-registry <REGISTRY>
```

Un dominio è una storia: non crearne uno nuovo per aggirare una quarantena o un inventario.

## Stato (read-only)

```
<STARK_RUNTIME>\python.exe -E -s -B -m research.run_session_orchestrator status --domain <DOMAIN> --reference-plan docs/LIVE_PAPER_MULTI_EPOCH_PLAN_1H.json
```

## Campagne pubbliche (solo con la tua autorizzazione)

Configurazione `STARK_ORCHESTRATOR_CONFIG_V1`. Tutte le chiavi sono obbligatorie e nessun limite ha un default:
- `mode`: RESEARCH, SHADOW o PAPER;
- `domain_root`;
- `registry` e `reference_plan`, come `{path, sha256}`;
- `economic`: `FROZEN_BASELINE_NO_EDGE_CLAIM` più la policy;
- `activity`: `min_samples`, `min_quotable_fraction`;
- `limits`;
- `session`: `{hours}`;
- `qualification_trial`: null, oppure il trial one-shot.

```
<STARK_RUNTIME>\python.exe -E -s -B -m research.run_session_orchestrator run --config <CONFIG> --research-argv "[\"--selector-config\", \"research/pair_selector_EXPLORATORY_UNVALIDATED_v1.json\", \"--duration-seconds\", \"600\"]"
```

- **SHADOW e PAPER** lanciano il runner pubblico con il piano orchestrato. Il registro di produzione oggi non qualifica nessuna modalità pubblica: il primo lancio richiede un `qualification_trial` dichiarato da te (`max_launches: 1`), e i prerequisiti devono essere qualificati.
- **PAPER**: dopo la pianificazione l'orchestratore attende in `WAIT_AUTHORIZATION` un file `control/consent-inbox/<plan_sha256>.json` scritto da te: un consenso nativo per quel piano e quel runtime, verificato e consumato dal runner. Senza consenso entro `max_authorization_wait_ms`: NO_SESSION, niente consumato.
- **Stop**: crea `<DOMAIN>/control/STOP`. Ai confini di stato la campagna va in STOPPED; una sessione live multi-epoch esegue il drain posseduto.

## Stati che richiedono te

- **QUARANTINED**: lancio interrotto, artefatto alterato, verdetto non verificabile o halt non pulito senza inventario. Nessuna ripresa automatica: serve una revisione con le evidenze.
- **BLOCKED_INVENTORY**: base residua. Serve una delle decisioni descritte in 04 §5.1.
