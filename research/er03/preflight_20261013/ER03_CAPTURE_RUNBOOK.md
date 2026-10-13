# ER03 — Requisiti e istruzioni per la successiva cattura pubblica

**NON ESEGUITO. Richiede autorizzazione esplicita per una nuova acquisizione di rete.** La richiesta ER03 §2/§11 vieta acquisizioni autonome. Le ricevute nella registry e l'autorizzazione ER02E storica non valgono per questo esperimento.

Un solo prossimo esperimento: una cattura di 1.800 s, ENA/USDT BNB/USDT INJ/USDT, dati pubblici MEXC, nessun ordine né paper operativo. Fissare l'orario UTC di avvio prima delle richieste, in un diverso orario locale rispetto alla sessione originale 20:10–20:41. Conservare tutti i prefissi e i fallimenti senza retry/sostituzione automatica.

## Prima dell'autorizzazione

Il protocollo 0.1 e la configurazione ricostruita sono già disponibili. Verificare manifest, sorgenti, spazio libero e runtime prima di rendere la cattura operativa. Non usare gli script Audit04 di replay con nuovi raw: i loro percorsi sono hard-coded sulla sessione storica. Nessun outcome della cattura candidata va letto prima del freeze del runner futuro.

## Dopo autorizzazione: preflight offline

Comandi PowerShell; `$er03ApprovedStartUtc` deve essere il valore autorizzato, scritto nel piano di acquisizione prima delle richieste. I comandi sotto non scelgono un orario autonomamente. I percorsi di codice sono quelli verificati in questo pacchetto; le destinazioni sono nuove e non sovrascrivono lo storico.

```powershell
$er03Python = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
$er03Repo = 'C:\Users\flavi\Documents\Python\Progetti\trading_bot'
$er03Evidence = 'C:\Users\flavi\Documents\Python\Progetti\stark_evidence'
$er03Package = 'C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee\outputs\economic_research_03_20261013'
if (-not (Test-Path variable:er03ApprovedStartUtc)) { throw 'Manca l’orario UTC autorizzato' }
$er03PlannedStart = [DateTimeOffset]::Parse($er03ApprovedStartUtc).ToUniversalTime()
$er03Capture = Join-Path $er03Package ('capture_' + $er03PlannedStart.ToString('yyyyMMddTHHmmssZ'))
if (Test-Path -LiteralPath $er03Capture) { throw 'Destinazione esistente: non sovrascrivere e non avviare un retry' }
New-Item -ItemType Directory -Path $er03Capture -ErrorAction Stop | Out-Null
Set-Location -LiteralPath $er03Repo
& $er03Python -B -s -c 'import sys; from market_data.market_files.validated_mexc import verify_installed_source; verify_installed_source(); print(sys.version)'
if ($LASTEXITCODE -ne 0) { throw 'Runtime/source pin non qualificati' }
git --no-optional-locks status --porcelain=v1 --untracked-files=all | Set-Content -LiteralPath (Join-Path $er03Capture 'git_status_launch.txt') -Encoding utf8
git --no-optional-locks rev-parse HEAD | Set-Content -LiteralPath (Join-Path $er03Capture 'launch_head.txt') -Encoding utf8
```

Scrivere esclusivamente in questa nuova cartella un `ACQUISITION_PLAN.json` con orario approvato, durata/simboli, protocollo SHA256, source pin e ambiente, regola no-retry, motivo della scelta temporale e registrazione dell'autorizzazione. Deve esistere prima delle richieste; non inserire segreti, chiavi o credenziali. Confrontare l'ambiente con `runtime_attestation.json` e tutti i file della configurazione congelata. Una differenza irrisolta ferma il preflight.

## Richieste pubbliche previste

Fotografia universe/history, 20 campioni di clock pre-selection, 3 bootstrap REST (uno per simbolo) e stream ticker/trades/depth per 30 minuti; una richiesta di clock di chiusura. Rate limiting e gli eventuali retry interni della libreria restano quelli del codice pinned; non aggiungere retry di intera cattura o bootstrap applicativo. Nessuna credenziale.

```powershell
& $er03Python -B -s -m research.export_discovery_inputs universe --output (Join-Path $er03Capture 'universe.json')
if ($LASTEXITCODE -ne 0) { throw 'Universe fallito: conservare artefatti, stop' }
& $er03Python -B -s -m research.export_discovery_inputs history --symbols ENA/USDT BNB/USDT INJ/USDT --universe-snapshot (Join-Path $er03Capture 'universe.json') --min-market-history-days 30 --output (Join-Path $er03Capture 'history.json')
if ($LASTEXITCODE -ne 0) { throw 'History fallito: conservare artefatti, stop' }
```

Valutare il file history con l'esistente `evaluate_market_history` come ER02E e registrare `history_evaluation.json`: `PASS_HISTORY_PROVEN` per tutti e tre, mercato API presente/attivo, LIMIT_MAKER in orderTypes. Non proseguire finché questo controllo non è completato. L'export universe **non contiene precisioni**, come l'addendum ER02E; la griglia è verificata successivamente contro i tick/step congelati, non inferita da campi assenti.

Immediatamente prima dello start approvato, eseguire il clock. Tutti i comandi di acquisizione devono avere console/log persistente nuovo. In caso di clock pre non valido, fermarsi **prima** della cattura; ER03 non eredita il fallback L_p1 di ER02E.

```powershell
& $er03Python -B -s (Join-Path $er03Evidence 'econ_research_02e\clock02e.py') pre (Join-Path $er03Capture 'clock_pre.ndjson')
if ($LASTEXITCODE -ne 0) { throw 'Pre-clock fallito: nessuna cattura' }
```

Verificare che il record finale sia SELECTION valido con la qualificazione originaria e expiry sufficiente per capture+closure; il solo exit code non prova tutte queste condizioni. Verificare che l'orario autorizzato sia ancora applicabile; se il preflight lo rende impossibile, registrare il fallimento e concordare una nuova run anziché rinviare autonomamente.

```powershell
& $er03Python -B -s -m research.run_mexc_validated_capture --symbols ENA/USDT BNB/USDT INJ/USDT --duration-seconds 1800 --recovery-policy FAIL_STOP --transport-recovery-policy FAIL_STOP --record-band-bps 100 --record-max-levels-per-side 5000 --output (Join-Path $er03Capture 'capture.raw.jsonl')
$er03CaptureExit = $LASTEXITCODE
# Eseguire la closure anche per un prefisso fallito se clock_pre è valido;
# non riavviare la cattura in nessun caso.
& $er03Python -B -s (Join-Path $er03Evidence 'econ_research_02e\clock02e.py') post (Join-Path $er03Capture 'clock_pre.ndjson') (Join-Path $er03Capture 'clock_post.json')
$er03ClosureExit = $LASTEXITCODE
```

Registrare separatamente i due exit code. `clock02e.py post` può registrare una closure non consistente anche con exit code zero: il gate controlla il contenuto. Interruzione, writer loss, incomplete summary, Q0 falsificato o closure mancante/non consistente = dataset non qualificato; conservare senza retry.

## Sigillatura e qualificazione offline

Registrare subito SHA256 di raw, summary, clock pre/post, console, piano, universe/history/evaluation e sorgenti. Il manifest deve usare una base relativa dichiarata e non includere sé stesso. Usare hash SHA256 via `Get-FileHash` con `-LiteralPath`, ordinamento deterministico e creazione esclusiva del manifest; registrare session_id, timestamp UTC, avvio scelto prima degli outcome e HEAD.

La sigillatura non approva la cattura: verificare tutti i criteri ER03_PROTOCOL §GATE1, completezza/raw-summary, counts, bande, final ACTIVE, recovery zero, nonce e lineage, timestamps e Q0 per ogni market record, griglia e continuità/ticker. Confrontare i range exchange/receive-wall con ER02E. Conservare tutte le esclusioni e il tempo perso per UNKNOWN.

`gridcheck02e.py` accetta esplicitamente raw/output/simboli e mantiene i metadati ER02C congelati; può quindi verificare la nuova griglia senza modificarlo:

```powershell
& $er03Python -B -s (Join-Path $er03Evidence 'econ_research_02e\gridcheck02e.py') (Join-Path $er03Capture 'capture.raw.jsonl') (Join-Path $er03Capture 'gridcheck.json') ENA/USDT BNB/USDT INJ/USDT
```

Controllare GRID_DEMONSTRATED per ciascun simbolo, non soltanto exit code. I loader Audit03/04 restano invece hard-coded sul raw storico; serve un qualificatore parametrizzato per Q0/lineage/continuità e un runner futuro validato su ER02E. Nessuna modifica alla griglia per ottenere un pass.

Se il data gate passa, sviluppare e congelare il runner ER03 isolato, validare con replay completo ER02E e test nativi, poi salvare manifest del freeze 1.0 **prima** del primo calcolo economico nuovo. Se fallisce, aggiornare solo qualificazione/decisione in una nuova versione e fermarsi. Non trasformare synthetic clock o simulazioni in una replica fuori campione.

## Riproduzione dei controlli già eseguiti

Per rieseguire senza sovrascrivere, copiare i soli nuovi script offline in una nuova directory sorella sotto `Project/outputs/`, mantenendo il workspace Project come root. Ogni script crea i propri output esclusivamente. `inventory.py before`, `verify_sources.py`, `resolve_manifest_conventions.py`, `historical_diagnostics.py`, `prepare_gate1_evidence.py` e `inventory.py after` non effettuano richieste di rete. Le prime versioni fallite sono conservate nei log e la versione corrente è hashata.

Regression adapter:

```powershell
& $er03Python -B -s -m unittest discover -s (Join-Path $er03Package '..\economic_code_audit_04') -p 'test_*.py' -v
```

Suite repository originale: `& $er03Python -B -s (Join-Path $er03Repo 'run_tests.py')`, da repo, output in una destinazione nuova. Richiede socket locale funzionante per asyncio; il blocco socketpair della sandbox è documentato, non si salta il test. I test live restano opt-in; nessun test precedente viene modificato.
