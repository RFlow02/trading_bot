# Markout Tolerance Counterfactual V1

Diagnostico interamente offline sul Targeted Research acquisito il **18 ottobre 2026**, IOTX/USDT e ZK/USDT. Non importa o avvia il runner di acquisizione: richiama soltanto le funzioni native di metriche, profilo e Selector. Nessuna modifica a observer, `markout_max_lag_seconds`, gate, strategia, Risk, Health o registro strumenti.

## Esecuzione PowerShell

Dal checkout di `feat/markout-tolerance-counterfactual-v1`:

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
$inputJson = 'C:\Users\flavi\Documents\Python\Progetti\stark_evidence\targeted_research\IOTX_ZK_600s_20261018_103856.json'
$out = Join-Path $env:USERPROFILE ('Downloads\stark_markout_tolerance_' + (Get-Date -Format 'yyyyMMdd_HHmmss'))
& $py -B -s -m research.markout_tolerance_diagnostic --input $inputJson --output $out
Get-Content (Join-Path $out 'diagnostic.md')
```

Per riprodurre il report dalla copia immutata inclusa nel branch, usare `docs\MARKOUT_TOLERANCE_COUNTERFACTUAL_V1\evidence\source_targeted.json` come input. SHA-256 originale: `7cfe7181f7301f94f786ae22599cfad5e17c931e623abcbabb95553cb4688489`.

La directory di output deve essere nuova. L'input non viene riscritto. Output: `diagnostic.json` integrale e `diagnostic.md` con tutte le 40 combinazioni coppia/lato/orizzonte/tolleranza. Sono accettati anche gli artefatti dell'orchestratore con il report nel campo `payload`.

Il comando verifica prima **sette uguaglianze canoniche JSON esatte**: campioni gross e post-fill per coppia, profili integrali per coppia, risultati integrali del Selector sulla coorte. Ordinamento delle chiavi e rappresentazione JSON di liste/chiavi numeriche vengono normalizzati; gli array e i valori non sono riordinati o arrotondati. I valori non finiti delle metriche native vengono esportati come indisponibili, come nel runner originale. Se la baseline diverge, `exit 2`, esito `BASELINE_MISMATCH_NO_QUALIFIED_COUNTERFACTUAL` e nessuna riga controfattuale. Mancanza di buffer, JSON ambiguo e serie fuori ordine vengono rifiutati. Non si ripara l'input.

Le tolleranze sono 250/350/400/500/750 ms, gli orizzonti 1/5 s. Il clock è quello **locale di ricezione** già registrato nei proxy, senza sostituirlo con il timestamp exchange. Si sceglie il primo mid registrato con `timestamp >= fill_time + horizon`; si accetta soltanto se il ritardo è `<= tolleranza`. Un primo prezzo non valido non viene scavalcato per cercarne uno successivo. Nessuna interpolazione temporale o di prezzo; un campione oltre la fine del file non viene inventato.

Per ogni proxy il JSON espone indice, target, primo campione, istante di disponibilità, orizzonte effettivo, ritardo, gap circostante e motivo dello scarto. Tiene separati match temporali, campioni post-fill utilizzabili, mancanza di campione dopo il target e dati prezzo/entry-mid indisponibili. `None`/`UNAVAILABLE` non viene convertito in una percentuale negativa dello 0%.

Le distribuzioni hanno min, p25, mediana, p75, p95 e max per tutti i candidati, quelli accettati e quelli scartati. I quantili sono **nearest rank**; la mediana è quella aritmetica convenzionale. I numeri esatti restano nel JSON; l'arrotondamento nel Markdown è solo di visualizzazione. Il confronto temporale avviene in secondi sui float originali, prima di qualsiasi formattazione.

Il Selector viene richiamato con la configurazione originale, incluso il suo orizzonte di 1 s. Solo i profili gross/post-fill controfattuali sono sostituiti in copie del profilo ricostruito. Il readout di disponibilità a 5 s usa il medesimo helper nativo ed è esplicitamente diagnostico: non cambia l'orizzonte della policy. Le altre feature, la coverage e tutti i gate restano invariati.

## Risultati e test

- [Report tecnico e raccomandazione](REPORT.md).
- [Tutte le 40 righe di statistiche e risultati del Selector](evidence/diagnostic.md).
- [Dati integrali con trace, distribuzioni e verifica baseline](evidence/diagnostic.json).
- [Qualificazione](QUALIFICATION.md).

```powershell
& $py -B -s -m unittest research.research_tests.test_markout_tolerance_diagnostic -v
& $py -B -s -m tools.run_suite FULL --output ..\markout_full_candidate
```

La FULL usa il runner parallelo ufficiale e la stessa raccolta del runner sequenziale. Non modificare il checkout mentre gira, come prescritto da `AGENTS.md`. Le prove di questo branch sono tutte offline; nessun nuovo dato MEXC e nessun ordine.
