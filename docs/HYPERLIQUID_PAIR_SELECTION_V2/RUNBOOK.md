# Acquisizione fissa, ricerca V2 e Paper locale

Usare un checkout pulito del branch approvato e Python3.14.7 con dipendenze del
repository. Tutte le destinazioni devono essere nuove ed esterne al checkout.
Non usare wallet o credenziali. Nessun comando di questa CLI invia ordini venue.

## Prima del feed

Preparare `windows.json`: almeno tre finestre, ciascuna <=1200s, non sovrapposte,
inizio futuro, regimi UTC8h veri. Per esempio tre finestre da 600s: due nella
fascia UTC corrente, la terza nella successiva. È un disegno di circa otto ore
di elapsed wall time, con 30 minuti nominali osservati; non simulare il trascorrere
del tempo. Lasciare almeno due minuti prima della prima finestra per REST/setup.
Evitare i confini di candela15m se si vuole riusare il warm-up senza refresh
durante una finestra. Uno scarto di avvio >250ms viene rifiutato, non corretto.

Gli oggetti hanno esattamente questi campi (i numeri sono epoch millisecondi da
scegliere prima dei dati, non copiare timestamp passati):

```json
[
  {"id":"w1","regime":"UTC_0","start_wall_ms":1,"end_wall_ms":2},
  {"id":"w2","regime":"UTC_0","start_wall_ms":3,"end_wall_ms":4},
  {"id":"w3","regime":"UTC_1","start_wall_ms":5,"end_wall_ms":6}
]
```

UTC_0 =00–08 UTC, UTC_1 =08–16, UTC_2 =16–24. Sono strati temporali; non costituiscono
una dimostrazione di regimi di volatilità diversi. Un futuro protocollo di regime
di volatilità richiede specificazione preregistrata e nuova qualificazione.

Preparare `classification.json`, indicizzato per **base token ID** verificato
contro metadata esatti e fonti indipendenti. Ogni voce: `nature` fra
NATIVE_CHAIN_TOKEN/NATIVE_PROTOCOL_TOKEN, `network="mainnet"`, `evidence` con
fonti/data/metodo, `checked_wall_ms` antecedente al piano. TOKENIZED_ASSET è
escluso, assente/ambiguo UNKNOWN. Il default vuoto è sicuro e non ammette asset.
Il nome HYPE o il flag isCanonical da soli non dimostrano la natura dell'asset.

Preparare eventualmente `assumptions.json`. I valori nativi riconosciuti sono
`independent_blocks_assumption="PREREGISTERED_INDEPENDENT_REPRESENTATIVE_BLOCKS"`
e `missingness_assumption="PREREGISTERED_NONINFORMATIVE"`. Richiedono una motivazione
scientifica; copiarli senza giustificazione non dimostra le ipotesi. Omettendoli
restano UNKNOWN e non si promuove. Non cambiare piano dopo aver visto gli esiti.

```powershell
$py = 'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe'
& $py -B -s -m research.run_hyperliquid_v2 prepare --output C:\stark_evidence\hl_design_01 --config .\config\hyperliquid_u1_paper_pilot_v1.json --windows C:\stark_evidence\windows.json --classification C:\stark_evidence\classification.json --assumptions C:\stark_evidence\assumptions.json --purpose VALIDATION --max-candidates 3
$plan = 'C:\stark_evidence\hl_design_01\plan.json'
$sha = (Get-FileHash -LiteralPath $plan -Algorithm SHA256).Hash.ToLowerInvariant()
```

`prepare` esegue solo discovery REST e congela identità, costi, limiti e finestre.
`PREREGISTRATION.json` contiene hash dei byte, hash canonico, source manifest e
preflight. Default per finestra:128MiB payload, <=516MiB fisici; totale tre
finestre <=1548MiB; 30000 frame,60000 eventi normalizzati, coda256, RSS soft stop
768MiB. La preflight controlla anche checkpoint4096/coin,8MiB globali. Le stime
serializzate non sono un limite di heap Python; RSS viene monitorata, non riservata
dall'OS. Mercati più attivi possono esaurire risorse: conservare il fallimento.

## Acquisizione, valutazione e confronto

```powershell
& $py -B -s -m research.run_hyperliquid_v2 acquire --plan $plan --plan-sha256 $sha --output C:\stark_evidence\hl_research_01 > C:\stark_evidence\hl_readout_01.json
& $py -B -s -m research.run_hyperliquid_v2 evaluate --plan $plan --plan-sha256 $sha --research C:\stark_evidence\hl_research_01 > C:\stark_evidence\hl_readout_replay_01.json
```

Il processo deve rimanere attivo fra le finestre per mantenere l'anchor monotonic.
Nessun resume dopo crash, riavvio o cambio sorgenti: conservare la cartella e
preregistrare un nuovo studio distinto, senza nascondere il tentativo fallito.
`ACQUISITION_END.json` mantiene anche finestre fallite. Non sostituire gap con
snapshot successivi o feed MEXC. Il builder verifica ogni manifest, journal,
checkpoint e seal. L'evaluation include confronto V1/V2 sullo stesso dataset,
coverage e markout, CI/sensibilità/regimi, shortlist e ragioni dei rifiuti.

Criteri minimi nativi:>=3 finestre,>=2 regimi,>=20 blocchi10s per lato/orizzonte,
coverage>=80%, missing osservabili<=20%, causality strict-entry250ms/markout250ms,
ipotesi dichiarate e non falsificate, sette gate non vacui preservati. Bastano
pochi dati mancanti in un mercato quieto per impedire una qualifica; è un risultato
scientifico legittimo. Censura al bordo è riportata separatamente.

## Paper U1 e replay

Solo uno studio VALIDATION qualificato può entrare nel percorso pubblico Paper.
La shortlist resta congelata; nessun candidato V2 significa zero sessioni Paper.
Il codice necessita di receipt OFFLINE_QUALIFIED attuale e source-bound, nel
perimetro PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY. La receipt non prova l'edge economico
e non abilita capability live. Dopo qualunque modifica dei sorgenti ripetere FULL,
review e qualificazione della release. Una receipt stale chiude l'ammissione.

La receipt deve anche contenere `v2_profile_sha256`, digest del profilo Research,
costi, fee, selector e U1. Cambiare freshness, banda depth o costi nel piano non
riusa automaticamente la stessa qualifica. Il profilo fornito copre soltanto la
configurazione pilot descritta. Resource cap, finestre, identità/classificazioni
e ipotesi sono comunque congelati nel piano, con controlli propri; non sono
certificati come empiricamente validi dalla receipt del codice.

Il builder offline applica anche <=200000eventi aggregati,128MiB default per
l'artifact complessivo e soft stop RSS. Per più di tre finestre abbassare i cap
per-window in un nuovo piano **prima** del feed rispettando il preflight; non
aggirare limiti durante una raccolta in corso. Una OOM non è stata provocata.

```powershell
& $py -B -s -m research.run_hyperliquid_v2 paper --plan $plan --plan-sha256 $sha --research C:\stark_evidence\hl_research_01 --output C:\stark_evidence\hl_paper_01 --seconds 180
& $py -B -s -m research.run_hyperliquid_v2 replay --plan $plan --plan-sha256 $sha --research C:\stark_evidence\hl_research_01 --capture C:\stark_evidence\hl_paper_01\capture --output C:\stark_evidence\hl_replay_01
```

Con shortlist vuota viene scritto solo `report.json` NO_V2_QUALIFIED_PAIRS, senza
aprire il Paper. Dopo una sessione, preservare capture/runtime/bucket/ordini
residui e report: non azzerare capitale per eludere recovery o contabilità.

La CLI storica `run_hyperliquid_paper run` richiede anch'essa piano/hash/research;
il confronto/replay dei vecchi capture V1 rimane disponibile e non è fallback.
Il percorso Python legacy `run_public` è conservato per regressioni e capture
storici; la nuova CLI pubblica invoca solo la factory V2.

## Accettazione e rollback

Il trial richiede oltre alla sufficienza V2 uno scenario economico U1 positivo
dopo fee/unwind/latency/downside, non una previsione di rendimento. Misurare poi
su nuovi studi preregistrati stabilità, falsi candidati e Paper U1 confrontabile.
Senza follow-up queste metriche sono UNKNOWN. Non dichiarare superiorità V2.

Per arrestare: interrompere il processo e conservare lo stato; nessuna liquidazione
automatica. Per rollback codice: nuovi commit di revert su branch di review, receipt
invalidata, nessun reset di master o cancellazione di evidenze. Non riattivare V1
silenziosamente. OMS/Risk/Accounting/MEXC non vengono riscritti dalla migrazione.
