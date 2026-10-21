# Rischi, rollback e accettazione incrementale

Feature8e2fa99 conserva il percorso precedente alla revisione e la receipt chiusa;
review contiene le correzioni e quella limitata al trial Paper. Non usare il
checkout originale sporco come sandbox: rimane preservato. Nessun merge master.

Rischi di regressione: hook di policy condiviso (guardie e firma legacy congelati),
parser iniettato nel registry (default MEXC invariato), partizione cash, differenze
legittime di quantità/PNL dopo fee nel base, costo medio e rounding, ordine eventi
con snapshot lenti, numero e costo dei record più ricchi, versioni di Python/SQLite
e dipendenze, limiti delle code e del journal. FULL/identità controllano casi
esistenti, non dimostrano assenza di ogni regressione.

Rollback: fermare il processo, conservare directory completa capture/runtime e
manifest; leggere in sola lettura. Tornare a branch/commit approvato o disattivare
la nuova CLI opt-in. Non cancellare journal o resettare budget per nascondere ordini
e inventario virtuale. Nessuna migrazione dei DB MEXC, nessun capitale live o
liquidazione. Non esiste stato remoto da annullare in questa consegna.

| Passo | Dipendenza | Criterio quantitativo prima di promozione |
| --- | --- | --- |
| Revisione umana e merge eventuale | questa consegna | 4462 identità master invarianti,4512 test verdi/skip dichiarati,0 finding HIGH aperti nel percorso locale coperto; approvazione separata |
| Calibrazione profilo HL | smoke + protocollo pre-registrato | misurare cadence/lag per capacità in più finestre; quantili/stale e coverage documentati;0 auto-ammissioni con metriche UNAVAILABLE |
| Campagna pubblica prolungata | profilo e budget approvati | 24h→72h con RAM/disco/queue misurati,0 overflow silenziosi,0 saldi negativi/identità diverse,100% input gap dichiarati; zero coppie ammesse resta valido |
| Recovery HL persistente | stato completo della campagna | crash in ogni frontiera, replay indipendente identico su ordini/Risk/token/costo/ledger;0 reset o capitale duplicato; veto nei gap non ricostruibili |
| V2 shadow HL | finestre/regimi/category semantics qualificati | protocollo nativo soddisfatto (almeno 3 finestre/2 regimi e assunzioni dichiarate);0 promozioni operative senza nuovo gate |
| Confronto U1/H1/U2 | capture e modello calibrati | stessi input/capitale, fee e queue sensitivity predefiniti, split temporali e intervalli di incertezza; nessuna soglia di rendimento inventata |
| Eventuale testnet gateway | nuovo progetto e autorizzazione | tutti i requisiti SECURITY_RECOVERY verificati con vettori/fault;0 azioni fuori allowlist; nessuna dipendenza da esiti Paper per dichiarare signer sicuro |

Decisioni/dati umani ancora necessari: durata/budget e spazio disco della prossima
campagna; profilo freshness economicamente tollerabile rispetto al feed scelto;
fee/rebate di scenario (nessun tier privato letto); soglie di esposizione/drawdown;
fonti annunci/listing e lifecycle instrument; protocollo e categorie V2; benchmark
eseguibili/markout e intervalli statistici; autorità sul capitale residuo. In futuro,
account/agent/revoca e policy sugli ordini esterni saranno un incarico distinto.

Un trasporto accetta durata fino a7 giorni ma budget di righe/byte/tradeID possono
fermare molto prima. Non promettere una campagna multi-day con i limiti pilot di
default; misurare footprint e fissare budget coerenti prima del passo24h/72h.
Il modello conserva campioni fino al limite: bounded non equivale a qualificazione
di memoria o latenza sul carico reale prolungato.
