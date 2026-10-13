# Decisione finale — ER03-INJ

**A — La differenza è riprodotta esattamente?** Sì.143096 righe INJ dei4 modelli sui2 raw, statistiche/IC originali e contrasto post-freeze esatti. ER03 NP−SC: dedup5s +0.136910110 bps [+.036227641;+.225185215]; per decisione +.005608637 [−.003741947;+.015699866]. ER02E coincide nel campione.

**B — Cosa la spiega nel simulatore?**201 invalidazioni di coda conosciuta al trade same-ms,2 invalidazioni alla prova snapshot,18 diversi recuperi EMPTY,12 differenze di conoscenza all'arrivo.233 traiettorie cambiate,215 con fill economici differenti. Conseguenze su fonte causativa/quantità/tempo:712 dedup comuni,29 aggiunti,3 rimossi; markout comune identico. La scomposizione aritmetica chiude esattamente.

**C — Cosa identificano le fonti?**296 ms condivisi e524 print, snapshot/linee/nonce/lineage, quantità e timing registrati. Si identificano le fonti del matcher condizionatamente alle sue regole. Non si identifica l'ordine exchange trade/book. Le17 collisioni H3 SC hanno più cause native e sono tutte fuori da quei tie: non coincidono coi12 arrivi ambigui.

**D — Cosa richiede ulteriori prove?** Sequenza wire cross-stream/sub-ms per la relazione snapshot/trade; L3/identità ordini per FIFO e cancellazioni; feed IDs per possibili duplicati upstream; risposte execution exchange per fill reali. Anche il wire ordering risolto, da solo, non identifica la coda né tutte le esecuzioni controfattuali.

**E — I gap nuovi invalidano ER03?** No. Le primarie e le inferenze storiche entro i modelli sono esattamente riprodotte. La review raffina soltanto le etichette del nuovo dossier. Collisioni e incertezza di ordinamento limitano l'interpretazione e restano esplicite; non trasformano il risultato in edge. Le parziali Decimal e l'esploratività del contrasto restano distinte dai JSON frozen.

**F — Stack qualificato per studio microprice separato?** Sì per avviare una ricerca **predittiva del mid**, con protocollo e controlli causali propri. Hash/Q0/replay, regressioni e disponibilità dei benchmark sono verificati. Questa qualificazione non certifica esecuzione o redditività, non dimostra potere predittivo del microprice e non autorizza una strategia operativa. Le8 failure/error preesistenti restano documentate e fuori dal perimetro del replay INJ validato.

**Unica azione raccomandata: `PROCEED_TO_MICROPRICE_RESEARCH`.** Un esperimento offline distinto, preregistrato e temporale, che valuti previsione del futuro mid con feature osservabili entro D e mantenga l'esecuzione reale NOT_IDENTIFIABLE. Non inseguire oltre un ordinamento assente da queste catture. Nessuna nuova acquisizione o studio microprice implementato in questo task; nessuna modifica produttiva, commit o push.
