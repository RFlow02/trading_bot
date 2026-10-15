# Riprodurre la consegna offline

Usare PowerShell e il runtime già attestato. I percorsi sotto sono esempi locali; scegliere sempre output nuovi.
Non usare -E nei test di hash seed. Nessun comando seguente avvia catture o sessioni Paper live.

~~~powershell
$py = 'C:/Users/flavi/Documents/Python/Progetti/stark_runtime/py3.14.7-sqlite3.54.0/python.exe'
$repo = 'C:/Users/flavi/Documents/Python/Progetti/trading_bot'
$ev = 'C:/Users/flavi/Documents/Python/Progetti/stark_evidence'
$pkg = "$ev/er05_fwd01_engineering_20261015"
Set-Location $repo
$env:PYTHONHASHSEED = '0'
~~~

L'archivio BASELINE_SOURCE.zip contiene la copia del commit base con i15 byte source-pin Windows preservati.
Estrarlo in una nuova directory, per esempio "$ev/fwd01_baseline_reproduction"; non sovrascrivere checkout o evidenza.
SOURCE_CHANGES.json elenca i file modificati con hash baseline/candidato.

## Suite selezionate e differenziale

~~~powershell
& $py -B -s research/ER05_FWD01_LIVE_PAPER_VALIDATION/suite_runner.py --repository $repo --output "$ev/fwd_tests_new.json" --module recovery.recovery_tests.test_fwd_incremental --module integration.integration_tests.test_fwd_forecast --module research.research_tests.test_fwd_tools
& $py -B -s research/ER05_FWD01_LIVE_PAPER_VALIDATION/engineering_bench.py --repository "$ev/fwd01_baseline_reproduction" --output "$ev/bench_base_new"
& $py -B -s research/ER05_FWD01_LIVE_PAPER_VALIDATION/engineering_bench.py --repository $repo --output "$ev/bench_candidate_new" --incremental
~~~

Confrontare cases[*].witness nei due RESULTS.json: le28 chiavi e i payload devono essere identici.
Per la suite completa omettere --module dal suite_runner; gli8 errori/failure da ambiente congelato sono descritti in VALIDATION_RESULTS.
Per pytest research usare il contesto offline_only e i percorsi elencati nel log research_regressions_seed12345.

## Prestazioni paired e crescita

~~~powershell
& $py -B -s research/ER05_FWD01_LIVE_PAPER_VALIDATION/paired_bench.py --baseline "$ev/fwd01_baseline_reproduction" --candidate $repo --evidence $ev --output "$ev/paired_new" --seconds 1200 --repeats 2
& $py -B -s research/ER05_FWD01_LIVE_PAPER_VALIDATION/engineering_bench.py --repository $repo --output "$ev/stress_new" --incremental --cycles 2000 --profile offline_churn --no-fills
& $py -B -s research/ER05_FWD01_LIVE_PAPER_VALIDATION/engineering_bench.py --repository $repo --output "$ev/workcount_new" --incremental --cycles 100 --profile-work --no-fills
& $py -B -s research/ER05_FWD01_LIVE_PAPER_VALIDATION/engineering_bench.py --repository $repo --output "$ev/checkpoint_new" --incremental --cycles 100 --instrument --no-fills
& $py -B -s research/ER05_FWD01_LIVE_PAPER_VALIDATION/microbench.py --repository $repo --catalog "$ev/er05_e3b4/catalog/venue.sqlite" --output "$ev/micro_new.json"
~~~

Ripetere historical_bench.py con --profile per il profilo CPU. L'harness storico richiede proprio i dati E2A dichiarati:
è un workload prestazionale versionato, non il percorso generico per catture nuove.
Per determinismo impostare PYTHONHASHSEED=12345 e confrontare SHA256 di SUMMARY/ORDERS/TRACE con seed0; i file devono coincidere.
Per i boundary usare recovery_boundaries --journal <journal completato/quiescente> --output <nuova directory>, separatamente con entrambi i seed.
Il tool crea COPIE fault troncate; non opera sul journal originale e non autorizza restore live.

## Piano e qualifica

~~~powershell
& $py -B -s -m research.ER05_FWD01_LIVE_PAPER_VALIDATION.plan --q0 "$ev/d1_4b6/public_shadow/summary.json" --metadata "$ev/trial5/paper_trial5/market_metadata.json" --output "$ev/plan_new"
& $py -B -s -m research.ER05_FWD01_LIVE_PAPER_VALIDATION.qualification --plan "$ev/plan_new/PLAN_DRAFT.json" --evidence-root $ev --output "$ev/qualification_new" --legacy-scenarios
~~~

L'esito atteso del nuovo piano è BLOCKED per Health, insieme ai42 scenari di compatibilità legacy.
Lo shape archiviato non è un Q0 valido per l'avvio attuale.

## Evidenza e Track P

Consultare --help di evidence, reference, journal_report, prospective e rest_sampler per i percorsi.
Usare il manifest originale già conservato nel pacchetto, non crearne uno nuovo per far passare evidenza cambiata.
evidence convert richiede --run, --output, --reference e --manifest; ogni output deve essere nuovo.
Reference e journal report restano separati dai raw e dichiarano i domini temporali.
journal_report non può qualificare L3/L4 mediante una lista manuale di classificazioni.

~~~powershell
& $py -B -s -m research.ER05_FWD01_LIVE_PAPER_VALIDATION.prospective prepare --config "$pkg/track_p_delivery/CAPTURE_CONFIG_DRAFT.json" --output "$ev/freeze_draft_new"
& $py -B -s -m research.ER05_FWD01_LIVE_PAPER_VALIDATION.prospective derive --input <nuovo_bundle_valido> --output <nuovo_protocollo.json>
& $py -B -s -m research.ER05_FWD01_LIVE_PAPER_VALIDATION.prospective analyse --input <bundle> --protocol <protocollo> --catalog <catalogo_derivato> --runs <runs> --output <analisi_nuova>
~~~

Prima costruire il catalogo con runner catalog --parent-protocol sul protocollo E3B-4; poi eseguire i4 scenari frozen tramite runner run.
Il binding DERIVED_PROTOCOL_V1 lega il nuovo catalogo al protocollo derivato e non ricicla il manifest del catalogo storico.
prepare lascia UTC e approvazione pending; validate catture incomplete prima delle metriche.
rest_sampler senza --live valida solo la configurazione. Non eseguire --live senza autorizzazione pubblica separata.

Il pacchetto include risultati raw, profili, manifest e SHA256 di inventario. Nessun test richiede credenziali, ordini, pagamenti o nuove installazioni.
