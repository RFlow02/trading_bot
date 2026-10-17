# Qualificazione offline

Il risultato macchina autorevole è `evidence/qualification.json`. I log completi di baseline e branch sono conservati con digest nello stesso dossier. Non sono state effettuate acquisizioni MEXC.

## Metodi

- Master originale in checkout separato: `9e5997b5495e0abbf06cbf6b8f71cb199481697d`.
- Suite completa tramite lo stesso `run_tests.load_tests`, stesso runtime Python 3.14.7 / CCXT 4.5.78. Un audit hook del runner di qualificazione blocca connessioni e DNS esterni; consente solo il socket locale richiesto da asyncio.
- Test mirati: `research.research_tests.test_balanced_discovery_v1`, `orchestration.orchestration_tests.test_balanced_discovery`, regressioni del runner, storico, ordering e ResearchSource.
- Differenziale: report completo e sequenza di chiamate del runner legacy identici byte per byte su flusso normale, prescreen-only, universo vuoto, quotazione nonfinite e filtro storico. Orologio e provenance vengono fissati uguali; le soglie non vengono cambiate. Digest comune: `45c8989aed075a212961a77bf9205c9d88c2a6eb28d369d294a7e19aee445330`.
- Snapshot reale salvato: 928 candidate, tre algoritmi sul medesimo file; zero nuove osservazioni. La provenienza e i limiti sono nel README.
- Mutazioni: sei difetti intenzionali su copia temporanea. Una mutazione conta KILLED soltanto se i test partono e riportano un fallimento, non se il processo non si avvia.

## Distinzione fra problemi della baseline e runner di verifica

La suite integrale originale registra 4.098 test, due failure, nove errori e tre skip preesistenti. Otto esiti non verdi derivano dal pin ambiente congelato della campagna di book coverage. Altri tre derivano dal runner esterno usato per questa qualificazione, che lasciava la propria directory su `sys.path`: l'attestazione nativa rifiuta correttamente quel percorso.

Il runner è stato corretto senza modificare runtime, attestazione, gate o test. Sono stati rieseguiti interamente i due moduli interessati (attestazione e piani/consenso/gate pubblici): 16 test PASS nel checkout originale e 16 PASS nel branch. I log delle suite integrali conservano comunque gli esiti originali, senza sottrarre errori dal loro riepilogo; i rerun corretti sono artefatti separati. Non si dichiara la suite integrale tutta verde. Le identità dei problemi rimasti e il confronto con il branch sono in `evidence/qualification.json`.

La suite integrale del branch registra 4.124 test: gli stessi due failure, nove errori e tre skip, con 26 nuovi test passati e nessun nuovo esito non verde. Dopo questa esecuzione un caso avversariale ha rivelato che Python considera uguali `1` e `1.0`, ma JSON li firma diversamente. Il controllo dei duplicati esatti è stato reso canonico; anche lo zero con segno è coperto. Sulla versione finale sono stati rieseguiti e passati tutti i 116 test pertinenti e le sei mutazioni. I digest dei sorgenti della suite integrale e quelli finali sono conservati separatamente: le sole differenze sono questa funzione dell'allocatore e la relativa prova. Non si attribuisce la suite integrale precedente a sorgenti modificati dopo la sua esecuzione.

## Proprietà sottoposte a prova

Determinismo con permutazioni e tie, prefissi del budget, invarianti su identità, nessuna modifica degli input, scale estreme, NaN/Infinity/null/stringhe/booleani, interi fuori scala, celle con valori tutti uguali, duplicati esatti e conflittuali, ID condivisi, confronto Pareto contro un oracle di dominanza indipendente, configurazioni invalide.

Sul runner reale con acquisizioni sostituite offline: nessuna candidata, warm-up fallito per tutti, sostituzione di una candidata, ultimo budget non divisibile per la dimensione della coorte, guasto tecnico, diagnostica mancante, filtro storico e riserve esaurite, parametri nativi invariati, nessuna selezione delle sostitute basata sui risultati del selector.

Sull'orchestratore: contatori limitati alla finestra finale, nessuna lettura metadata aggiuntiva nell'opt-in, listing UNKNOWN che blocca una fixture qualificata, conservazione integrale del report con riferimento verificabile, nessun indebolimento di un gate FAIL. Le regressioni esistenti coprono consenso, Recovery, capitale, inventario, gate pubblici e owner.

## Mutazioni riproducibili

```powershell
& $py -E -s -B -m research.qualify_discovery_mutations --output <directory_nuova_fuori_checkout>
```

1. Ordine per spread sostituito alla copertura.
2. Misure invalide ammesse alla preparazione.
3. Budget residuo delle osservazioni ignorato.
4. Contatori di attività mescolati fra finestre.
5. Listing sconosciuto ammesso senza veto.
6. Diagnostica tecnica dell'osservazione ignorata.

Non sono prove economiche. Errori di ambiente presenti nella baseline devono essere riportati e confrontati per identità; non vengono eliminati, saltati o normalizzati via modifiche del runtime. Il fallimento iniziale del sandbox nel socketpair di asyncio è stato diagnosticato con traceback prima di rilanciare gli stessi test in un contesto che consente loopback.
