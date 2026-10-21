# Review, integrazione e prossimo esperimento

## Integrazione proposta, non eseguita

1. Revisionare prima la catena già richiesta: master07b461f → Paper b5f2047 →
   V2 c017d1d → qualificazione6294738 → questo branch. Non importare audit-only
   branch come dipendenze operative. Verificare i remote refs correnti.
2. Confrontare prima6294738..a4c69a6: le estrazioni sono equivalenti e il solo
   cambiamento decisionale richiesto è l'associazione HL esatta ai confini.
   Accettazione:0test baseline rimossi/alterati,3skip preesistenti,source/profile
   e manifest integri, zero profili diagnostici nel percorso selettivo.
3. Dopo approvazione umana al merge, preservare le dipendenze. Se master avanza,
   oppure si usa squash/cherry-pick, congelare il nuovo tree ed eseguire FULL,
   identità e nuova receipt su quel tree. Nessuna receipt valida per sola ancestry.
4. Non unire al checkout operativo le modifiche locali del pair selector senza
   una decisione separata. Non sovrascrivere il file sporco o gli untracked.
5. Nessuna attivazione Paper reale/pubblica positiva finché V2 non produce un
   candidato autentico e Registry/Portfolio/Risk/OMS non lo ammettono. Una review
   del codice non approva uno studio di ore né un gateway live.

## Rollback e regressioni

Preservare raw, piani, journal, ordini Paper, saldi, lease e prefissi OPEN. Fermare
il controller prima del rollback, senza cancellazioni/liquidazioni venue.
Usare nuovi commit di revert in ordine inverso, senza reset/force-push master.
Una receipt del tree cambiato diventa stale. Non attivare V1 come fallback.

I profili Q05/Q07 sono isolati e possono essere rimossi insieme ai loro test/
consumer diagnostici senza cambiare admission. Revert Q06 reintroduce il difetto
di confine HL: impedirne la promozione senza nuova qualifica. Revert Q04 ripristina
il caricamento CCXT; rieseguire test, import proof e full identity. Nessun rollback
del codice consente di riscrivere i source pin delle campagne precedenti.

## Esperimento utile prima di una campagna lunga

Non eseguire la proposta storica di otto ore con gli stessi limiti. Il prossimo
passo è un esperimento di **osservabilità**, non di rendimento. Due alternative:

| Alternativa | Cosa può dimostrare | Dipendenza/costo | Criterio |
|---|---|---|---|
| Contratto primario dei bucket + oracle completo | Lower bound aggregato corretto | Definizione ufficiale di rounding/intervalli/size e stato L4 allineato |0sovrastime su ogni fixture e ogni blocco verificabile; nessuna promozione con contratto incerto|
| Fast L2 per BBO, slow full L2 per depth | Quote realmente osservate più spesso | Nuovo recorder/profile con canali separati e budget preregistrato |Source/receive/expiry reali;0match fuori250ms,0entry non causali; missing residua esplicita|

Fast L2 ha cinque livelli: non risolve da solo la profondità10bps. I payload L2
non riportano i parametri di aggregazione/feed: usare connessioni/profile distinti,
registrare subscription/ack e identità della sorgente. Nessuna modifica alla
subscription attuale o al protocollo V2 è inclusa qui.

Proposta pronta per una successiva approvazione:3finestre esplorative fisse60s,
due asset già identificati (@107,@142), confronti simultanei BBO/slow-L2/fast-L2,
massimo2WS,0reconnect,queue256,raw32MiB/finestra,event20000/finestra,60000totali,
RSSsoft768MiB,watchdog complessivo360s. Quantificare prima preflight checkpoint/
disco e il costo del secondo canale; se non rientra, nuovo piano prima dei dati.
Non è un avvio autorizzato o eseguito di questa consegna.

Output richiesti: quattro celle BID/ASK×1/5s, censura distinta, tabella incrociata
entry/futuro, delta dei match su identici trade, lag/source-age/processing,
coverage e depth UNKNOWN invariati. Accettazione software:0look-ahead,0refresh
da deadline/duplicato,0source mixing non identificato, replay esatto e risorse nei
cap. Non fissare una percentuale di PASS da ottenere; se la missingness resta
elevata, riportarla senza estendere la tolleranza o cambiare gli orizzonti.

Per la depth, prima ottenere intervalli verificabili. Dati intervalli certificati
[a_j,b_j], size q_j e banda vera B, il contributo garantito di un bucket interamente
contenuto in B è a_j*q_j; per bucket che attraversano il confine il bound garantito
può essere0, pur lasciando il notional esatto UNKNOWN. Il test sperimentale
condizionale incluso verifica questa disuguaglianza contro book oracle; non prova
che Hyperliquid utilizzi quegli intervalli. Senza quel collegamento non esiste
un adapter aggregato qualificabile. Un nodo L4 è un'alternativa tecnicamente
documentata, con nuovo budget/hardware e controlli di continuità da approvare.

Solo dopo osservabilità sufficiente: nuovo protocollo VALIDATION antecedente ai
dati, classificazioni motivate,>=3finestre/>=2regimi/>=20blocchi per cella,
missing<=20%,coverage>=80%, ipotesi scientifiche difendibili e tutti i gate nativi.
Il numero di blocchi non è N indipendente; CI e costi restano condizionali.

## Decisioni/dati umani ancora necessari

- Contratto verificabile di aggregazione/spread oppure budget e fonte per L4.
- Budget per il confronto fast/slow e disegno preregistrato, senza selezione dei
  tentativi favorevoli; nessuna campagna multi-hour avviata automaticamente.
- Natura economica dei token UNKNOWN e fonti legate a ID/network esatti.
- Giustificazione di indipendenza/rappresentatività e missingness; non basta
  cambiare le stringhe delle ipotesi per qualificare un campione.
- Eventuale fix/riqualifica del matcher float MEXC: mantenuto intenzionalmente
  invariato nel presente perimetro HL.
- Approvazione del merge e successivo piano di validazione; nessuna decisione
  qui autorizza wallet, firme, trading reale o ordini testnet.
