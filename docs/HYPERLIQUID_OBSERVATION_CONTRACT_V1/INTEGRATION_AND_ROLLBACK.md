# Integrazione, prossima verifica e rollback

## Matrice dei componenti

| Componente | Decisione | Motivo |
|---|---|---|
| Parser L2 full precision / snapshot replacement | REUSE | Identità, ordinamento e forma strict conservati |
| Somma visibile esatta | REUSE | Estrazione Fraction già verificata, senza aggregazione |
| ResearchChannels / replay | ADAPT | Intervalli e fonte quote separati, compatibilità default |
| Gate minimo e qualificazione del profilo | ADD | Prova matematica, provenance e receipt distinta |
| Ranking V1 | REUSE per confronto | Nessun fallback o feature inventata |
| Statistica e ranking economico V2 | REUSE / ADAPT solo contratto di gate | Nessun cambiamento a formule, soglie, blocchi o costi |
| U1 / Registry / Portfolio / Risk / OMS / Paper / Accounting / Journal | REUSE | Sorgenti identici, passaggio nativo sintetico verificato |
| Feed FAST_5 | ADAPT | Request, envelope e piano espliciti, prova pubblica e qualifica offline |
| Dati mancanti futuri | UNKNOWN | Nessun feed discreto garantisce un prezzo a ogni deadline |

## Utilizzo deliberato

`prepare --data-profile HL_FULL_PRECISION_MINIMUM_DEPTH_OBSERVED_QUOTES_V1 --l2-feed FAST_5` congela il nuovo contratto. Sono i default espliciti del nuovo prepare CLI; per confronto usare SLOW_20. I vecchi piani non cambiano. Il Paper sceglie la receipt corrispondente al piano: hyperliquid_observation_paper_qualification_v1.json per fast, hyperliquid_slow_observation_paper_qualification_v1.json per slow e hyperliquid_v2_paper_qualification_v1.json per legacy; un override con hash diverso viene rifiutato. La receipt certifica soltanto codice/profilo offline: restano necessari veri dati VALIDATION ricostruiti, tutti i gate e una shortlist qualificata. Nessuna promozione dei dati esplorativi; in assenza di coppie l'esito è NO_V2_QUALIFIED_PAIRS.

I due valori Research 8 s e Paper/Risk 5 s sono dichiarati e vincolati, non resi uguali per convenienza. Se un book è vecchio oltre il limite operativo il veto è atteso, anche se era ancora utilizzabile nella diversa finestra di studio. La source age viene considerata oltre alla receipt age. Nessun calendario di snapshot di 0,5 s viene assunto come SLA.

## Accettazione prima del merge

1. Revisionare proof e nuovo contratto: i limiti inferiori non devono superare un oracle completo, il gate PASS non deve derivare da un valore ignoto, FAIL deve essere dimostrato e tutte le soglie devono restare congelate.
2. Verificare la FULL, le identità originali, source/profile manifest e gli hash degli archivi. Le receipt devono riferirsi agli stessi sorgenti finali; dopo ulteriori modifiche decadono.
3. Verificare il test nativo V2→Registry→Portfolio→U1→Risk→OMS→Paper→Accounting→Journal e replay esatto, con V1 vietato come fallback.
4. Revisionare le limitazioni pubbliche. Nessun requisito di accettazione richiede una shortlist non vuota: una qualifica scientifica deve poter fallire.
5. Solo dopo revisione umana decidere il merge; qui non viene eseguito. Lo stack esistente viene aggiornato sullo stesso branch, senza nuovi branch remoti intermedi.

## Esperimento successivo mirato

Il confronto simultaneo fast/slow è stato eseguito: fast aggiunge osservazioni, ma non elimina la missingness. Il prossimo esperimento deve misurare la sufficienza del profilo fast congelato per lato/orizzonte e motivare indipendenza e missingness, con un disegno distinto e temporalmente successivo alla scelta. Conservare tutti i risultati e fallimenti. Una sonda esplorativa non può qualificare sé stessa retroattivamente.

Se nessun feed supportato identifica il protocollo congelato, occorre una decisione scientifica sul nuovo estimando: per esempio markout al primo prezzo realmente osservato con lag esplicitato, oppure un protocollo con banda temporale preregistrata e analisi di sensibilità. Non chiamarlo ancora markout entro 250 ms e non dichiarare comparabilità diretta. I dati per la nuova validazione devono essere successivi alla scelta del profilo e includere almeno i regimi/finestre richiesti dal protocollo; una campagna multi-hour richiede una nuova autorizzazione. Nessuna stima di rendimento viene inventata.

## Rischi e rollback

Rischi principali: confondere floor con profondità esatta, falsare replenishment dalle variazioni del prefisso, conteggiare un duplicato come refresh, usare quote obsolete dopo fonti più recenti, confondere min delle persistenze con simultaneità, promuovere una receipt di codice a qualifica dei dati. Tutti sono esplicitati e coperti nei limiti indicati.

Rollback del comportamento: usare un piano legacy congelato e la corrispondente receipt aggiornata per gli stessi sorgenti, conservando recording e dominio persistente. Non riutilizzare lo stesso recording sotto un piano/profilo diverso. Rollback del codice: commit di revert delle correzioni di questo round o checkout dell'ultimo commit qualificato, con receipt corrispondente; non reset/force-push o cancellazione di cronologia. Non eliminare journal o inventario per far ripartire una sessione. Nessuna pulizia di branch/worktree senza un'istruzione esplicita distinta.

## Decisioni e dati ancora necessari

- Revisione umana della semantica di ammissione del nuovo profilo e merge.
- Classificazione token-ID verificabile e assunzioni statistiche non informative/indipendenza motivate; il semplice flag nel piano non le dimostra.
- Conferma del disegno di validazione FAST_5 e dell'eventuale nuovo estimando se la missingness persiste.
- Autorizzazione e budget per una campagna separata con regimi temporali sufficienti.
- Fee/tier reali, esecuzione, queue, adverse selection, costi e inventario: non identificati da questo smoke.
