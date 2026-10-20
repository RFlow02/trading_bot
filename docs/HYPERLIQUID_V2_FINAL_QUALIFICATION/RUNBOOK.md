# Riproduzione e avvio controllato

Usare un checkout isolato del branch di qualificazione. Python effettivamente
testato3.14.7; nessuna installazione di SDK, coincurve, wallet o librerie di firma
è necessaria per queste CLI pubbliche/offline. Le dipendenze CCXT transitive
restano quelle del repository. Non usare file ambiente con credenziali.

## Riprodurre lo studio consegnato senza rete

Estrarre `evidence/PUBLIC_SMOKE.zip` in una directory NUOVA esterna al checkout,
per esempio `C:\stark_evidence\replay_smoke_01`. Conservare hash/manifest.
Per PUBLIC_SMOKE usare un checkout isolato al commit9915031: il source pin rifiuta correttamente sorgenti successivi. Per RELEASE_SMOKE usare il commit definitivo4e8d838 o la consegna corrente; struttura e comandi sono identici. Nel checkout corrispondente:

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
$study = 'C:\stark_evidence\replay_smoke_01'
$plan = Join-Path $study 'design\plan.json'
$sha = (Get-FileHash -LiteralPath $plan -Algorithm SHA256).Hash.ToLowerInvariant()
& $py -B -s -m research.run_hyperliquid_v2 evaluate --plan $plan --plan-sha256 $sha --research "$study\research" > "$study\recomputed.json"
& $py -B -s -m research.run_hyperliquid_v2_diagnostics --plan $plan --plan-sha256 $sha --research "$study\research" --output "$study\diagnostics_new.json"
```

Source manifest produttivo deve coincidere. Il readout canonico atteso è
`0b2b18ec9135cfb4f12d3652bccadc70ba3bb838730c5b83286222663228377d`.
Comparare JSON canonico, non l'indentazione del file. CLI evaluate include
evidence, selection e confronto V1/V2; non esiste un comando di fallback V1.
L'output diagnostico usa creazione esclusiva, non sovrascrive un risultato.

Il capture è EXPLORATORY e non può avviare Paper pubblico. `PAPER_ADMISSION.json`
registra NO_V2_QUALIFIED_PAIRS,0sessioni,0ordini. La CLI Paper rifiuta comunque
un piano esplorativo; non cambiare il purpose per aggirarla.

L'esperimento aggregato è in `AGGREGATION_EXPERIMENT.zip`; i rifiuti parser e i
36raw sono parte del risultato. La proiezione POSTHOC è separata in analysis,
con codice riproducibile nel bundle. Non importarla nel builder nativo.

## Test e confronto identità

```powershell
& $py -B -s -m unittest research.research_tests.test_hyperliquid_v2 research.research_tests.test_hyperliquid_v2_review research.research_tests.test_hyperliquid_v2_qualification -v
& $py -B -s -m tools.run_suite FULL --jobs 8 --output C:\stark_evidence\full_new
```

Il primo comando comprende l'end-to-end sintetico su due coppie con V1 forbidden.
Niente FULL concorrente al feed. Non editare il checkout durante FULL.
Estrarre `ALL_SUITE_WORKER_STREAMS.zip` in un percorso esterno e usare:

```powershell
& $py -B -s -m tools.compare_runs C:\stark_evidence\suite_archive\baseline C:\stark_evidence\full_new --output C:\stark_evidence\identity_new.json
```

Il confronto baseline→nuovo segnala11identità aggiunte; accettazione regressioni:
only_in_reference vuoto e status_changed vuoto. Per due run dello stesso HEAD,
richiedere identità esattamente uguali. Non confrontare soltanto i totali.

## Prerequisiti della campagna lunga — non eseguita

Leggere VALIDATION_PROTOCOL e APPROVAL/HOLD nel freeze della proposta. Il mandato
M5 vieta campagne di ore/giorni senza approvazione preventiva del budget. In questa
consegna nessuna automazione o acquisizione lunga viene programmata o avviata.

Risolvere osservabilità e ipotesi scientifiche, approvare calendario/risorse,
predisporre nuovi file windows/classification/assumptions/limits. Se si modifica
un qualsiasi claim, data o ipotesi, creare un NUOVO piano e una nuova destinazione,
mai riscrivere lo studio consegnato. Le ipotesi UNKNOWN restano bloccanti per la
qualifica; un'approvazione operativa non dimostra indipendenza statistica.

Solo dopo quelle decisioni, con inizio futuro e almeno2min di setup:

```powershell
& $py -B -s -m research.run_hyperliquid_v2 prepare --output C:\stark_evidence\approved_design_01 --config .\config\hyperliquid_u1_paper_pilot_v1.json --windows C:\stark_evidence\approved_windows.json --classification C:\stark_evidence\approved_classification.json --assumptions C:\stark_evidence\approved_assumptions.json --research-limits C:\stark_evidence\approved_limits.json --purpose VALIDATION --coins '@107' 'PURR/USDC' '@1'
$plan = 'C:\stark_evidence\approved_design_01\plan.json'
$sha = (Get-FileHash -LiteralPath $plan -Algorithm SHA256).Hash.ToLowerInvariant()
& $py -B -s -m research.run_hyperliquid_v2 acquire --plan $plan --plan-sha256 $sha --output C:\stark_evidence\approved_research_01 > C:\stark_evidence\approved_readout_01.json
```

`prepare` usa solo metadata pubblici; `acquire` ricontrolla identità/stato, fetch
candele chiuse e tre feed pubblici. Gli argomenti --coins sono wire identity da
metadata, non nomi da indovinare. Nessuna sostituzione automatica di coin o finestra.
Una pausa fra finestre è prevista; stesso processo/clock, non avviare un secondo
processo. Monitorare CPU/disco come da protocollo; RSS e cap sono soft fail-closed.

## Selection, U1 Paper e replay futuri

Prima rieseguire il sintetico a due coppie. Poi valutare lo studio e le ragioni
di esclusione. Se ranking vuoto fermarsi. Solo una VALIDATION autenticamente
qualificata, receipt corrente del codice/profilo e autorizzazione al trial locale:

```powershell
& $py -B -s -m research.run_hyperliquid_v2 paper --plan $plan --plan-sha256 $sha --research C:\stark_evidence\approved_research_01 --output C:\stark_evidence\paper_01 --seconds 180
& $py -B -s -m research.run_hyperliquid_v2 replay --plan $plan --plan-sha256 $sha --research C:\stark_evidence\approved_research_01 --capture C:\stark_evidence\paper_01\capture --output C:\stark_evidence\paper_replay_01
```

Su VALIDATION senza candidati, Paper scrive solo NO_V2_QUALIFIED_PAIRS e non apre
sessioni. Con sessioni, preservare runtime, lease, capture, ordini e saldi; niente
reset o nuova root per eludere predecessore/residui. Dopo modifica produttiva
la receipt precedente è stale; ripetere qualifica prima del nuovo trial.

Arresto/interruzione: conservare ogni file, inclusi OPEN/UNAVAILABLE e motivi;
nessun resume Research automatico. Nessuna cancellazione o liquidazione venue,
perché questo percorso non contiene un gateway live. Per un nuovo tentativo
preregistrare un altro studio, con registro esplicito del fallimento precedente.

Il nuovo smoke RELEASE_SMOKE.zip appartiene ai sorgenti4e8d838. PUBLIC_SMOKE.zip è lo studio empirico precedente9915031 e non va ricostruito con una release diversa. Il fix warm-up viene prima dell’attesa per gli strati lontani: nessuna REST fatta ore prima è riutilizzata come warm-up corrente.

Digest atteso del readout RELEASE_SMOKE: `85d695613dffcef0ace5e407d927f4c4f8053a7bed5d6e3108d93e45e35db9f0`. Utilizzare sempre il piano e l’hash estratti dal rispettivo ZIP, senza scambiarli con PUBLIC_SMOKE.

Per il checkout corrente usare FINAL_GATE_PROBE.zip con lo stesso schema di comandi: piano design/plan.json, raw research/. Digest atteso `4aed050f7498fd246c2d7c1fcb4bf6a2b424199a43816134e953a5d6d0861f78`. PUBLIC_SMOKE richiede9915031; RELEASE_SMOKE richiede4e8d838. Non usare sorgenti differenti aggirando il pin. La CLI Paper ora conserva observation_coins del piano, senza nuova selezione top-volume.
