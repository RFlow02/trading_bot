# Qualifica del diagnostico offline

Base `origin/master`: `913cd933764bfe1f2b0588d4166d595bd190e92d`. Branch: `feat/markout-tolerance-counterfactual-v1`.

- **19 nuovi test deterministici: PASS**. Coprono tutti i 40 conteggi del dato acquisito, baseline completa, identità degli input, side/entry edge, assenza di mid futuri, invalidità del primo mid, limite inclusivo e float appena oltre il limite, duplicati temporali, serie non ordinate, dati alterati e rifiuti CLI.
- **FULL parallela base:** 4191 test in 198.83 s, {'ok': 4188, 'skip': 3}, **PASS**.
- **FULL parallela branch:** 4210 test in 201.45 s, {'ok': 4207, 'skip': 3}, **PASS**.
- Identità verificate dal runner ufficiale; l'insieme base è incluso in quello del branch. Esattamente 19 nuove identità, tutte del nuovo modulo. Nessun test rimosso, nuovo skip, errore di fixture o problema di identità. I tre skip storici sono gli stessi della base.
- Il checkout di ciascuna suite è rimasto immutato durante la sua esecuzione, come richiede AGENTS.md. Nessuna modifica al runner o alla sua selezione.
- **Sette confronti canonici esatti** per il replay a 250 ms: campioni gross/post-fill per coppia, due profili integrali, risultati integrali della coorte nel Selector. Tutti i digest coincidono. Quaranta righe controfattuali e trace per ogni proxy disponibili nel report.
- Verificati invariati tutti i percorsi nativi di observer/metriche/Selector, Quote, OMS, Paper, Risk, Health, Accounting, Recovery, orchestrazione, registro, tool di test e configurazioni.
- Due blocchi PowerShell validati sintatticamente; input originale conservato byte per byte, SHA `7cfe7181f7301f94f786ae22599cfad5e17c931e623abcbabb95553cb4688489`.

## Revisione e autocorrezione

I test impediscono di arrotondare un ritardo per farlo rientrare, scegliere il campione precedente/più vicino, saltare il primo mid non valido o sostituire statistiche indisponibili con zero. Il dato acquisito riproduce gli otto ritardi IOTX BID indicati dall'operatore, inclusi i tre gap multi-secondo.

La revisione ha corretto un caso di robustezza del nuovo diagnostico: metadata di tipo errato potevano generare AttributeError anziché un rifiuto controllato. Ora gli oggetti top-level malformati vengono rifiutati e un test li copre. I quantili descrittivi sono nearest rank, senza interpolazione dei timestamp o dei prezzi.

Il primo test CLI nel sandbox Windows ha incontrato un rifiuto dei permessi sulla sua directory temporanea. È stato rieseguito nel runtime locale usato dalla FULL, senza modificare codice, test o soglie per aggirare il problema. I test CLI bloccano socket e DNS; l'intero lavoro legge soltanto il JSON già acquisito.

## Limiti delle conclusioni

Una sola finestra, pochi proxy e possibili dipendenze fra proxy: non è una qualifica economica o una stima di edge. La freshness per singolo mid non è ricostruibile dai buffer. Il campionamento più frequente è valutato tramite conteggi e geometria, senza inventare i mid non acquisiti e senza misurare CPU di un run inesistente. Nessuna nuova acquisizione, modifica di tolleranza, gate, strategia o consenso; nessun ordine o merge su master.

I due SUITE_REPORT integrali sono conservati in evidence. `qualification.json` registra identità e hash; `EVIDENCE_MANIFEST.json` verifica i byte degli artefatti. Il report tecnico distingue i match recuperabili dalla discretizzazione e gli intervalli senza un dato utilizzabile vicino al target.
