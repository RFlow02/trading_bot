# Sicurezza e recovery

L'esecuzione è locale e virtuale. Solo /info con spotMetaAndAssetCtxs,
candleSnapshot/l2Book e WS l2Book/bbo/trades; nessuna query account, exchange
action inviata, firma, wallet, agent, chiave, seed, trasferimento o ordine testnet.
L'indirizzo zero del vecchio modello è namespace Paper, non un wallet creato.
Payload ALO unsigned verificati prima del routing al simulatore; nessun adapter
CCXT di trading creato. Coincurve/SDK ufficiale non sono necessari a questa CLI.
CCXT installato4.5.78 resta dipendenza del progetto, non autorità di esecuzione HL.

Una shortlist richiede V1 eligible+rankable, receipt sorgenti e profilo coerenti,
origin/scope/network/policy, configurazione Paper autorizzata, KAMA chiusa e book
fresco. Capabilities produttive restano non qualificate; la registry concede solo
QUALIFICATION_TRIAL one-shot nel dominio della campagna. Un nuovo processo non
deve riutilizzare quel dominio per azzerare saldi o ledger.

Raw capture append-only nel DurableJournal nativo, WAL e sync nativi. Capture
COMPLETE indica arresto/seal della registrazione, non certifica che la rete non
abbia perso eventi: gap e status della campagna restano parte della prova.
Hash è integrità locale, non autenticità crittografica della venue o attestazione
indipendente. Process death lascia OPEN: lettura del prefisso solo esplicita,
nessuna promozione a loss-free. Reader in sola lettura e generatori chiusi.

Clock domains: exchange timestamp per ordinamento/fill; monotonic locale di
ricezione bus e processing per conoscibilità/stale; wall locale per scostamento
exchange e chiusura candele. Ricezione source conservata a parte. Reorder finito,
budget saturato o evento troppo tardo → quarantena; niente eviction silenziosa.
Gap/futuro/stale dopo avvio invalidano Paper. Non si sintetizzano fill o feedback
successivi all'ultima frontiera osservata, neanche per rendere flat l'arresto.
Orders/reserve/capitale residui sono registrati; shortlist congelata e rotazione
vietata. Chiusura tenta tutti gli owner; primary failure resta visibile.

Restart operativo con inventario HL è OPEN: i checkpoint nativi esistenti non
vengono dichiarati compatibili automaticamente con il nuovo control plane.
Disponibili replay/inspection causali in nuovo dominio; nessun reset automatico
del Trading ID Store, Accounting o ledger per inventare una ripresa qualificata.
Il dedup pubblico è limitato100k identità per strumento e termina a budget, non
promette continuità infinita. La cattura è la fonte durevole del prefisso.

Prima di un futuro gateway, incarico separato e nuova autorizzazione: signer
isolato/azioni allowlist; EIP-712 verificata con vettori ufficiali; nonce durevole
monotono coordinato tra processi e reti; lease del signer; account address distinto
dall'agent; revoca provata; replay protection; timeout/ordini incerti senza retry
cieco; query autorevoli ordini/fill/balances e cloid; dedup REST/WS; cancellazione
e riconciliazione in gap; feeToken/builderFee; separazione testnet/mainnet; gestione
chiavi fuori journal/log; rollout testnet con criteri propri. Queste capacità
restano assenti, non vengono simulate come se fossero già qualificate.

Fonti ricontrollate:
[WS payload e identità](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions),
[precisione](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/tick-and-lot-size),
[fee](https://hyperliquid.gitbook.io/hyperliquid-docs/trading/fees).
Le scelte di signer/nonce qui sono requisiti futuri, non implementazioni validate.
