# Hyperliquid Causal Markout Remediation V1

Aggiornamento dopo la review: [classificazione corretta, nuova FULL e ricevute correnti](CLASSIFICATION_REVIEW/REPORT.md). Le sezioni seguenti descrivono la release precedente preservata.

Branch locale `fix/hl-causal-markout-remediation-v1`; base `63d6199705d9671526311a8626b1be279c811f21`. Commit dei sorgenti `f60a24651a579145be96b80c8e774ea66cf2dc99`. Sorgenti finali `8d381a5b4fd633f8d4cdd7d217837b694d3bf44c103ca497fa463e382af3c8e9`.

## Risultato e dieci risposte

1. I **52 entry-mid mancanti** di @107 sono 52 combinazioni proxy/orizzonte appartenenti a **28 trade pubblici distinti**, con primo ostacolo nell'entry. Tutte hanno un'ultima quotazione strettamente precedente nel tempo exchange distante **257–545 ms**, oltre il contratto 250 ms. In tutti i 52 casi esiste anche una quotazione già ricevuta con timestamp exchange uguale al trade: non dimostra un prezzo precedente al trade all'interno di quel millisecondo. Non si usa come entry e non si interpola il tratto non osservato.
2. **Zero dei 52** deriva dai difetti di matching dimostrati in questa revisione. Nessuna osservazione autentica viene recuperata o nuovamente scartata.
3. **Tutti i 52** restano non osservabili sotto il contratto nativo fissato. I test provano anche che i dati arrivati dopo il trade non possono riparare retroattivamente l'entry.
4. Le **15 future quote tardive** sono le prime quotazioni ricevute dopo i rispettivi orizzonti, con ritardi **252–774 ms**. La sequenza raw non contiene quotazioni ammissibili nella fascia 0–250 ms. Quattro hanno contemporaneamente entry stale; il ledger conserva entrambi gli ostacoli senza contarli due volte.
5. Corretti due difetti riprodotti: perdita di una quotazione valida dietro oltre 1000 aggiornamenti già ricevuti, e refresh da duplicato nel matcher HL chiamato direttamente. Il percorso normale di proiezione già deduplicava: il secondo era un difetto latente dell'API di replay, non la causa delle 52 entry mancanti. Aggiunti rifiuti espliciti di rollback/conflitto al confine del matcher, diagnostica causale versionata, provenienza fino al record raw e ricostruzione storica separata.
6. **Missingness nativa invariata** in tutte le 24 celle dei sei strumenti. @107 conserva 50 validi, 52 entry stale come causa principale, 15 future tardive e 1 censura, su 118 combinazioni. Per la missingness statistica il censurato è escluso dal denominatore.
7. Nessuna differenza nativa su cui fare inferenza statistica. I due campioni esplorativi di 120 secondi non dimostrano indipendenza o edge: 118 risultati non sono 118 trade, né trade indipendenti. Il numero di blocchi popolati rimane insufficiente.
8. **Nessuna modifica dell'eligibility**: tutti gli shadow nativi e le statistiche sono identici. Nessun mercato è promosso; le capture storiche restano legate ai vecchi sorgenti e vengono rifiutate dal percorso nativo corrente.
9. **Tre receipt correnti PASS**, rigenerate col protocollo ufficiale dopo FULL congelata: **4745 test, 4742 PASS, 3 SKIP**. Conservate tutte le 4725 identità precedenti con gli stessi esiti; 310 file dei test preesistenti invariati. Verificate 45 mutazioni di configurazione e 6 ricevute stale/ritoccate, tutte REFUSED.
10. Prossimo test: un disegno preregistrato di tre finestre da 600 secondi in almeno due regimi UTC, con gli stessi due estimandi separati, identità esplicite e budget dichiarati. È una proposta, non un'acquisizione eseguita; dettagli in NEXT_EXPERIMENT.md.

Verifica indipendente: **318 combinazioni** ricostruite direttamente dai messaggi wire, scansione completa dei prefissi e aritmetica indipendente, senza proiezione o matcher di produzione. M0 riproduce esattamente entrambi gli acquire_output storici, non solo i conteggi di @107.

L'estimatore Research FIRST_OBSERVED_AFTER_HORIZON esistente misura separatamente 61 risultati disponibili per @107, contro i 50 della misura nativa; gli 11 aggiuntivi non entrano nei campioni nativi né nelle autorizzazioni.

Originale e capture preservati byte per byte. Nessuna nuova acquisizione, sessione Paper, connessione a wallet/account, push o merge.

[Cause](ROOT_CAUSES.md) · [Codice](CODE_CHANGES.md) · [Confronto](BEFORE_AFTER.md) · [Temporale](TEMPORAL_ANALYSIS.md) · [Test](TEST_EVIDENCE.md) · [Release](RELEASE_VERIFICATION.md) · [Limiti](REMAINING_LIMITATIONS.md) · [Esperimento](NEXT_EXPERIMENT.md).
