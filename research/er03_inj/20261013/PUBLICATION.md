# ER03-INJ — documentazione pubblicata

Questa cartella contiene i dieci documenti conclusivi, MODEL_DIFFERENCES.csv e le evidenze compatte del precedente studio offline. Le copie originali sono identiche byte per byte. RESEARCH_SUMMARY.json estrae metriche, riconciliazione, statistiche e decomposizioni da diagnostic_results.json, senza ricalcoli.

Gli enunciati «nessun commit/push» nei documenti originali descrivono il perimetro dello studio concluso. In seguito, l'utente ha autorizzato esplicitamente «committa e pusha gli ultimi docs». Questa pubblicazione documentale attua tale richiesta; protocollo, risultati e report storici restano preservati.

## Lettura

- [Report completo](EXECUTIVE_RESEARCH_REPORT.md) e [decisione A–F](FINAL_DECISION.md).
- [Causalità](CAUSALITY_ANALYSIS.md), [statistica](STATISTICAL_SENSITIVITY.md), [test](TEST_RESULTS.md), [limiti](LIMITATIONS.md).
- [Confronto degli ordini](MODEL_DIFFERENCES.csv), [sintesi numerica](RESEARCH_SUMMARY.json) e [classificazione rivista](reviewed_classification.json).

## Archivio completo e riproduzione

I riferimenti a EVENT_DOSSIER.json, *.attribution.json, traces/, replay/ e script nei documenti si riferiscono al pacchetto completo locale:

`C:/Users/flavi/.codex/.chatgpt-projects/g-p-6a9c6fde5e58819199b2a9af42d34eee/outputs/ER03_INJ_TEMPORAL_IDENTIFIABILITY_20261013`

Questi file e i raw non sono contenuti nella cartella documentale. [REPRODUCE.md](REPRODUCE.md) indica runtime, dipendenze e sequenza di riproduzione da tale pacchetto, in una directory nuova. I percorsi raw/Q0 e gli hash sono in source_integrity.json; il freeze delle definizioni diagnostiche è in DIAGNOSTIC_FREEZE.json.

GENERATED_EXTERNAL.sha256 è la copia esatta del manifest dei300 artefatti dell'archivio completo: i suoi percorsi si risolvono rispetto alla radice locale appena indicata, non a questa cartella. DOCUMENTATION.sha256 verifica invece tutti i file della presente cartella, escluso il manifest stesso. L'attributo locale -text preserva i byte sigillati senza conversione automatica degli a capo.

La conclusione resta PROCEED_TO_MICROPRICE_RESEARCH per uno studio predittivo distinto, mantenendo NOT_IDENTIFIABLE per l'esecuzione reale. La pubblicazione non avvia un nuovo esperimento.
