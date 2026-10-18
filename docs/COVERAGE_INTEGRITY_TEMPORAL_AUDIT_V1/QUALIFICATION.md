# Qualificazione del diagnostico coverage

Base esatta: `e1ec1f8991f1394af8870ff3cb825b2ef8052520`. Branch secondario: `feat/coverage-integrity-temporal-audit-v1`. La baseline è stata eseguita in un checkout detached dedicato, senza interferire con gli altri worktree. Master non è stato modificato.

| Controllo | Esito |
|---|---|
| Test mirati | 53 PASS: 34 nuovi + 19 regressioni del diagnostico markout |
| FULL baseline, runner ufficiale 16 worker | 4.210 test, 4.207 ok + 3 skip, PASS, 205,08 s |
| FULL candidato, runner ufficiale 16 worker | 4.244 test, 4.241 ok + 3 skip, PASS, 186,84 s |
| Identità | Tutte le 4.210 precedenti conservate; esattamente 34 aggiunte del nuovo modulo |
| Esiti precedenti | Identici: nessun nuovo skip, failure, errore di fixture o identità |
| Integrità input | SHA-256 atteso verificato prima di parsing/analisi |
| Replay | Nove confronti canonici esatti, compresi profili integrali e Selector |
| Riproducibilità CLI | JSON/Markdown identici byte per byte su due directory di output; socket e DNS bloccati |
| Guida PowerShell | Due blocchi validati dal parser PowerShell |
| Confini | Tutti i file preesistenti invariati salvo attributi dei nuovi artefatti |

Runtime delle suite: `C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\python.exe`, con `-B -s -m tools.run_suite FULL`. Nessun runner/test modificato o selezionato per mascherare esiti. Ogni checkout è rimasto fermo durante la rispettiva FULL. Le differenze di durata non sono un benchmark del diagnostico o un'affermazione sulle prestazioni a 200 ms.

Gli SUITE_REPORT integrali, i log mirati e `qualification.json` sono in `evidence/`. Quest'ultimo conserva le 34 nuove identità e i tre skip storici. `EVIDENCE_MANIFEST.json` include hash degli artefatti, sorgenti, documenti e input originale già conservato nel precedente audit; il dataset non viene duplicato né riscritto. Il JSON coverage conserva anche gli hash dei sorgenti nativi usati dal replay.

## Revisione e autocorrezione

- Verificato con un caso disgiunto che il minimo può sovrastimare l'intersezione; poi verificato separatamente che nel dato reale la differenza è zero. Nessun difetto ipotetico viene presentato come causa empirica del FAIL.
- Scoperto e corretto nel nuovo diagnostico il caso in cui due estremi finiti producono una durata infinita per overflow. Il test ora lo rifiuta, coerentemente col costruttore nativo del profilo.
- La revisione ha aggiunto il rifiuto di cadenze nulle e contatori di scarto impossibili: una cadenza zero avrebbe potuto causare divisione per zero anziché un errore controllato. La suite mirata è stata rieseguita dopo la correzione, prima della FULL finale.
- Separata la sensibilità del solo denominatore 600 s dalla misura realmente ritagliata a 600 s, evitando di presentare tempo di una finestra più lunga come coverage sul periodo richiesto.
- Il report non attribuisce 10,265 s al tempo CPU: registra lo span osservato e dichiara non identificabili le componenti. Anche l'ipotesi primo/ultimo record = primo/ultimo tentativo è esplicita, non trasformata in misura certa.
- Test contro modifiche dell'input, baseline alterata, JSON duplicato/non finito, gap appena oltre il confine, duplicati temporali, nulli e valori non rappresentabili, finestre malformate, assenza di durata, supporti disgiunti e perdita doppio-conteggiata. Gli scenari sono assenti quando la baseline diverge.
- Test dei contratti nativi freshness: limiti inclusivi, ogni canale stale/futuro/mancante, ready distinto da fresh, veto book sovrapposto e trade storico non equivalente a flow stale. Nessuna funzione operativa è stata corretta o rilassata.

## Limiti della qualifica

Si qualifica un diagnostico offline, non una nuova policy. Un solo dataset non qualifica freshness continua, una nuova cadenza o un cutoff diverso. La telemetria opt-in è progettata nel protocollo ma non integrata né attivata nell'observer. Nessun dato a 200 ms è inventato, nessuna acquisizione MEXC o chiamata di rete eseguita dal diagnostico, nessun ordine o Paper. Commit e push riguardano solo il branch secondario; nessun merge su master.
