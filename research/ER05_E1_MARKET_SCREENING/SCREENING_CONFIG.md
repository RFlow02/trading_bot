# Configurazione ER05-E1

File operativo obbligatorio: [screening_config.json](screening_config.json). Il comando richiede il percorso esplicito; rifiuta campi sconosciuti, valori non finiti/negativi, count/timeout non interi positivi, altro exchange/quote/type e cambiamenti della strategia reference. Non legge blacklist, credenziali o default di un bot.

| Parametro | Valore di questa preparazione |
|---|---|
| Exchange / tipo / quote | MEXC / Spot / USDT |
| Eligibility | spot, active, ID nell'elenco trading API, metadata LIMIT_MAKER |
| Quote volume 24h | ≥100.000 USDT, campo raw riportato |
| Spread snapshot | 3 ≤ bps ≤100, limiti inclusivi Decimal |
| Shortlist | Al più 20, senza inventare membri per raggiungere 20 |
| Blacklist | Nessuna; non è un parametro accettato |
| Budget controllo minimi | 300 USDT, verifica minimum-only; non è capitale disponibile |
| Livelli / k / step | 3 per lato / 2 / 2 |
| Target / decay | 300 USDT per lato / 1 per lato |
| Inventory skew strength | 0, nessun account fittizio |
| VolatilityConfig / SizingConfig | Nessuno; dati relativi UNAVAILABLE |
| min_spread_bps QuoteConfig | 0, valore della reference ER05-C/D3; il pre-screen separato applica 3–100 |
| Request / overall / close timeout | 15 s / 75 s / fino a15 s |
| Acquisizione | Una richiesta per ciascuno dei quattro endpoint pubblici; niente retry/loop |

I 100 USDT per livello sono calcolati dalla ripartizione originale, prima di accorpamenti, filtri, amount floor, inventario, fee, capitale o Risk. Il budget 300 serve a non confondere un mercato con minimum 101 con uno tecnicamente compatibile con la ladder: il primo può passare il budget ma fallire la successiva geometria. Il test lo dimostra. Non è una stima di budget operativo ottimale.

Il file separato non sostituisce lo script live storico, che conserva budget 10 e soglia volume 20.000. Le funzioni Selector preesistenti non hanno nuovi default e non sono modificate. I confronti degli algoritmi con gli stessi parametri e con quelli dello script storico sono entrambi salvati.

La shortlist richiede gate snapshot e termini validi su entrambi i lati dopo la reale normalizzazione. PASS = 3/3 compatibili con minimi/griglia; PARTIAL = numero ridotto visibile, con almeno un termine per lato; FAIL/UNAVAILABLE esclusi dalla shortlist tecnica e mantenuti nell'audit. Non si forza il sistema a ripristinare livelli coincidenti. P&L/fill/depth/persistenza non sono criteri implementati.

Quote, volume, minimi e griglie mancanti non ricevono default numerici. Il modo precision è dichiarato nell'input/CCXT; SIGNIFICANT_DIGITS è non qualificato. Cost/amount minima espliciti pari a zero sono dati noti, distinti da None; amount/tick step devono essere strettamente positivi. Metadata incompleti danno UNAVAILABLE.
