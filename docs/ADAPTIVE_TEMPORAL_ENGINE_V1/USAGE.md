# Utilizzo e replay

Il branch introduce ricerca temporale; non autorizza ordini. Configurazioni di esempio in `config/temporal_*_v1.json`. Gli orizzonti sono ns interi arbitrari entro i budget, non una lista fissa.

## Analisi offline a memoria limitata

Dalla root del repository, usando il runtime Python qualificato:

```text
python -B -m research.run_temporal --input docs/ADAPTIVE_TEMPORAL_ENGINE_V1/examples/synthetic_events.jsonl --configuration config/temporal_legacy_equivalent_v1.json --output PERCORSO_NUOVO/evidence.jsonl --start-ns 0 --end-ns 6000000000
```

Il percorso di output deve essere nuovo; non viene sovrascritto. Il default CLI è streaming: header, policy adattive quando necessarie, osservazioni e footer di completamento. I risultati possono arrivare in ordine di disponibilità; per confronto semantico la chiave è venue/instrument/channel/reference_id/horizon_ns. Il footer lega hash incrementale, conteggi e riepilogo. L'indice temporaneo SQLite è esclusivo dell'analisi e viene rimosso; non è un journal operativo.

Per verificare senza caricare i campioni in memoria:

```python
from research.research_files.temporal_stream_io import verify_stream
receipt = verify_stream("PERCORSO_NUOVO/evidence.jsonl", require_current_source=True)
print(receipt["observations"], receipt["source_matches_current"])
```

Un file troncato, alterato, senza footer o con versione di completamento sconosciuta viene rifiutato. `require_current_source=True` richiede la stessa implementazione. Per ispezionare evidenza storica con sorgenti diversi, lasciare il default `False`, controllare il manifest registrato e mantenere esplicito che non è una qualifica del codice corrente. L'hash prova consistenza del file, non autenticità esterna o autorizzazione al trading.

`--batch` richiede esplicitamente il report JSON completo in RAM. Anche `TemporalObservationEngine.run(...)` resta una API batch di compatibilità. Non usarli per attendersi memoria piatta su dataset crescenti. Il default streaming mantiene stato limitato per stream e usa lo storico su disco; chi legge l'output deve iterarlo, senza convertirlo in una lista completa.

Per configurare separatamente cache e query batch tramite API:

```python
import json
from common.temporal_config import TemporalConfig
from research.research_files.temporal_stream_io import StreamResources, stream_evidence

temporal = TemporalConfig.from_payload(json.load(open("config/temporal_adaptive_v1.json")))
resources = StreamResources(**json.load(open("config/temporal_stream_resources_v1.json")))
footer = stream_evidence(event_iterator, "NUOVO_OUTPUT.jsonl",
    config=temporal, resources=resources, start_ns=start_ns, end_ns=end_ns)
```

`event_iterator` deve fornire `ObservationEvent` immutabili in ordine causale di ricezione/applicazione, con identità esatte e clock-domain coerente. Gap/disconnessioni devono essere forniti esplicitamente. Timestamp del writer non equivalgono al processing timestamp. Non inventare quote intermedie o heartbeat di prezzo.

## Ricerca V2 Hyperliquid

Il comando esistente `research.run_hyperliquid_v2 prepare` accetta l'opzione aggiuntiva:

```text
--temporal-config config/temporal_adaptive_v1.json
```

La configurazione viene validata prima dell'accesso ai metadata e congelata nel piano. `acquire` conserva raw/checkpoint/seal; `evaluate` e `replay` ricostruiscono con plan/source pin. Si aggiungono `temporal_evidence` e `temporal_shadow`, separati dal canale/statistica legacy. La selezione aggiunge `TEMPORAL_PROFILE_REQUIRES_SEPARATE_QUALIFICATION`: nessun ranking operativo eredita i nuovi estimandi. Risk e freshness operativa restano invariati.

Il builder nativo V2 conserva i report completi delle sue finestre bounded, per compatibilità. La memoria piatta dimostrata riguarda il percorso temporale streaming, non una promessa che collezionare tutti i report nativi o tutti gli eventi del recorder sia gratuito. Per nuovi consumatori di grandi stream usare l'API incrementale; una migrazione del formato scientifico operativo richiede una qualifica distinta.

I piani senza `temporal_config` mantengono il contratto nativo precedente. Le receipt storiche restano source-bound e non vengono aggiornate in silenzio: il nuovo checkout ha manifest diverso. Per riprodurre un capture storico usare il suo sorgente originale, oppure una proiezione forense esplicitamente etichettata come nel probe `compare_saved.py`.

## Cambiare orizzonti o tolleranze

Copiare un esempio fuori dal repository, impostare profilo/estimando e durate validate, quindi congelare il payload effettivo prima dei dati. Eventuali override devono essere dichiarati e cambiano hash. Non scegliere la tolleranza sulla base del risultato futuro che si desidera recuperare. Orizzonti oltre la finestra producono censura; warm-up adattivo insufficiente produce UNAVAILABLE. Queste condizioni non vengono nascoste allargando Risk o cancellando finestre.

I probe offline e i comandi di test sono in `TEST_EVIDENCE.md`. La successiva campagna pubblica lunga, la qualifica operativa e qualsiasi merge richiedono una decisione distinta; nessun ordine è necessario per usare questi strumenti offline.
