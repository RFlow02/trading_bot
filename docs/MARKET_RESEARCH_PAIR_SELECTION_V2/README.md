# Market Research & Pair Selection V2

Branch `feat/market-research-pair-selector-v2`, base master `d76e24e`.
Protocollo congelato **prima del codice**: commit `ee7bbb6`, [PROTOCOL_V1.md](PROTOCOL_V1.md).
Audit verificato: `1069dd2`, senza importarne automaticamente le conclusioni.

Implementazione Research opt-in e strumenti offline. V1 resta il default; nessuna
integrazione della V2 nell'orchestratore, nessun ordine o Paper. Nessuna acquisizione
live è stata eseguita per questo programma. Il perimetro offline è qualificato;
performance live, dipendenza statistica reale e redditività restano non qualificate.

- [REPORT.md](REPORT.md): risposte alle 11 domande, risultati e limiti.
- [ARCHITECTURE.md](ARCHITECTURE.md): contratti nuovi/preservati e provenienza.
- [RISKS_AND_ROLLBACK.md](RISKS_AND_ROLLBACK.md): rischi, promozione e rollback.
- `evidence/`: FULL per milestone, confronti per identità, matrice avversariale,
  risorse, verifiche dell'audit e manifest SHA-256. I dataset estesi sono esterni.
- `CHANGED_FILES.txt`: lista esatta dei file della consegna.

## Riproduzione offline in PowerShell

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
$repo = 'C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee\market_research_pair_selector_v2'
Set-Location $repo
$suiteOut = Join-Path $env:TEMP ('stark-v2-suite-' + [guid]::NewGuid().ToString('N'))
& $py -B -s -m tools.run_suite FULL --output $suiteOut
$qualificationOut = Join-Path $env:TEMP ('stark-v2-qualification-' + [guid]::NewGuid().ToString('N'))
& $py -B -s -m research.qualify_research_v2 --output $qualificationOut
```

Il secondo comando esegue 18 scenari sintetici e nove processi di benchmark. Non
apre feed MEXC. Output e registrazioni sono fuori dal repository; ogni destinazione
deve essere nuova. I byte del builder sono deterministici a parità di input e parametri;
tempi, RSS e timestamp di una nuova esecuzione di benchmark non lo sono.

Per una registrazione **già acquisita con questa versione**, senza rete:

```powershell
$recording = 'C:\stark_evidence\v2_window_01\events'
$acquisition = 'C:\stark_evidence\v2_window_01\session.json'
$readout = Join-Path $env:TEMP ('stark-v2-readout-' + [guid]::NewGuid().ToString('N') + '.json')
& $py -B -s -m research.build_research_evidence --recording $recording --acquisition-report $acquisition --output $readout
```

Il vecchio JSON Targeted e la sola telemetria non contengono gli eventi necessari:
non possono essere convertiti retroattivamente in una nuova registrazione qualificata.
Il builder restituisce `UNAVAILABLE` (exit 2) su input incompleti o incompatibili.

Per classificare tutte le finestre di un piano fisso, copiare `plan.example.json`
in una directory esterna, stabilire prima finestre e ipotesi e conservarne il digest.
`preregistered` è una dichiarazione dell'operatore, non una prova crittografica della
data. Il file d'esempio ha ipotesi UNKNOWN e non può produrre sufficienza statistica.

```powershell
$plan = 'C:\stark_evidence\research_v2_plan.json'
$planSha = (Get-FileHash -LiteralPath $plan -Algorithm SHA256).Hash.ToLowerInvariant()
$shadow = Join-Path $env:TEMP ('stark-v2-shadow-' + [guid]::NewGuid().ToString('N') + '.json')
& $py -B -s -m research.run_pair_selection_v2 --plan $plan --plan-sha256 $planSha --output $shadow
```

Stati: DATA_INVALID, ACQUISITION_FAILURE, CAMPAIGN_INVALID, OBSERVED_UNSUITABLE,
NOT_ASSESSABLE, INSUFFICIENT_EVIDENCE, BUDGET_EXHAUSTED, RESEARCH_CANDIDATE (precedenza e classi di
ragioni: REVIEW_ADVERSARIAL.md). Exit 2 per invalidità
tecnica; uno stato economico non è dedotto dal codice di uscita. RESEARCH_CANDIDATE
è soltanto shadow e condizionale alle ipotesi del piano, mai autorizzazione operativa.

## Comando per una futura acquisizione pubblica — NON eseguito

Richiede un'autorizzazione live separata. Il seguente esempio osserva IOTX/USDT e
ZK/USDT per 600 secondi nominali simultanei, con bootstrap nativo osservato e
readiness Research per capacità. Ogni simbolo attraversa ancora l'ammissione nativa.
Il runner non contiene un percorso di invio ordini. La durata reale include warm-up,
sleep relativo, elaborazione e chiusura. Non è stata cambiata la cadenza default.

```powershell
$capture = Join-Path $env:TEMP ('stark-v2-capture-' + [guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $capture | Out-Null
& $py -B -s -m research.run_pair_selection --target-symbols IOTX/USDT ZK/USDT --duration-seconds 600 --sample-interval-seconds 0.5 --selector-config .\research\pair_selector_EXPLORATORY_UNVALIDATED_v1.json --research-bootstrap OBSERVE --research-capabilities --record-market-events (Join-Path $capture 'events') --output (Join-Path $capture 'session.json')
```

Omettendo `--research-capabilities`, la sola registrazione mantiene la readiness V1:
senza primo trade l'observer continua a fallire il warm-up. Con il flag esplicito,
quote/depth possono essere osservate; i record e profili V1 continuano a richiedere
le condizioni native e non vengono fabbricati. `MARKOUT_READY` significa capacità
di canale, **non** presenza di un match futuro a 1/5 secondi.

`--research-bootstrap FIRST_DELTA_SEED` è un esperimento isolato: il controesempio
REST arretrato dimostra che può essere peggiore della baseline. Nessuna raccomandazione
di promozione. Tutte le opzioni nuove richiedono Targeted Research; OFF è invariato.
