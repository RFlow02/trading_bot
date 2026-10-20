# Registry pilota e questioni aperte

Il registry congelato nel piano smoke è ripubblicato in analysis senza modificarne
i claim. Una sola natura è verificata in questo pilota: HYPE, mainnet, pair107,
token index150, base token ID `0x0d01dc56dcaaca66ad901c959b4011ec`; quote token
USDC `0x6d1e7cde53ba9467b783cb7c530ce054`.

Identità: confronto dei metadata ufficiali effettivamente ricevuti con la
[mappa degli asset ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/asset-ids).
Natura nativa: [documentazione HyperCore/HyperEVM](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/hyperevm/hypercore-less-than-greater-than-hyperevm-transfers).
Verifica esterna dell'esatto token ID: [documentazione sviluppatori 0x](https://docs.0x.org/cross-chain/cross-chain-api/guides/cross-chain-swaps-to-hypercore).
La classificazione riguarda natura e identità, non qualità del mercato o edge.

UBTC, UETH, PURR, HFUN e QQQX mantengono identità verificate ma natura UNKNOWN
nel registro. Non si trasferisce la natura economica di BTC/ETH a un claim
custodial dal nome simile. [Unit](https://docs.hyperunit.xyz/) descrive una
tokenization layer, ma non è stato verificato qui il linkage issuer-specific
di ciascun token ID. Il contratto ERC20 di PURR nei metadata non viene trasformato
automaticamente in classificazione NATIVE_PROTOCOL_TOKEN senza chiarire tassonomia
e natura economica. Strumenti verificati come tokenizzati sarebbero EXCLUDED;
UNKNOWN è già deny-by-default e non richiede forzare una categoria per bloccarli.

I nomi nelle tabelle empiriche sono etichette dei metadata, non evidenza di natura.
Non vengono usati `conceptPlates` MEXC, né `isCanonical` come qualifica. Network
mainnet e testnet non sono intercambiabili. Nessun wallet, account o user state
è stato interrogato per questa verifica.

Provenance: timestamp del claim prima del piano, metadata ufficiale congelato nel
piano e risposta raw precedente con SHA; note di verifica via web connector.
I cinque tentativi di download diretto delle pagine hanno dato403, registrato:
non si pubblicano pagine originali inventate. URL primari, claim letto e metodo
sono in PRIMARY_SOURCE_NOTES.json. I claim locali restano soggetti a review.

Per aggiornare: raccogliere fonte primaria che leghi ID esatto, network e natura;
salvare risposta/hash, data e stato; far revisionare tassonomia/claim; creare
registry_v2 con hash e nuovo piano PRIMA di dati nuovi. Non editare registry_v1
o il piano smoke per ricalcolare una qualifica favorevole. Cambiare registro
rompe correttamente il bind del piano agli header dei vecchi capture.

Decisioni ancora necessarie: natura dei claim custodial, supporto di token HIP-1
non utility/meme nella tassonomia esistente, fonti di issuer/deployer e frequenza
di revisione. Nessuna decisione viene dedotta da ticker, volume o risultato della
strategia. Una volta supportato, un asset deve ancora passare il protocollo V2,
scenario economico e tutti i gate Paper; il registry non è una shortlist.
