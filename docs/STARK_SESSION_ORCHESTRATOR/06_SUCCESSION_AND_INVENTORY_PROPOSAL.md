# Proposta: inventario persistente, successione cross-symbol e consenso multi-symbol

Stato: **PROPOSTA — richiede la tua decisione**. Nessun contratto congelato (Recovery, Risk, consenso,
semantica economica) è stato modificato. Il prototipo offline `orchestration/succession_ledger.py` dimostra
la semantica contabile e la verificabilità, restando fail-closed nei percorsi non qualificati.

## 0. Fatti verificati che guidano la proposta

| Fatto | Fonte |
|---|---|
| Una sessione con acquisti netti termina in `HALT_NOT_CLEAN`. Il marker di quarantena ha `reason=HALT_NOT_CLEAN` e la base resta (5,8 / 9,0 ETH nei fixture). Ordini tutti terminali, latch NORMAL, nessuna coda | sonde offline, `carry_conditions` |
| La successione nativa richiede un predecessore CLEAN, flat, NORMAL, con fee identiche e Accounting identico, simbolo compreso | `fresh_session._verify_previous` |
| Il preflight nativo richiede un GENESIS senza effetti e flat: una sessione non si arma con base > 0 | `fresh_session.observe_shadow` ("Shadow requires effect-free genesis owners") |
| `halt()` certifica CLEAN solo con base = 0 | `fresh_session.halt` |
| Il marker di quarantena del caso con inventario riporta `paper_failed: true` | marker nativo, da chiarire (§1.6) |
| La strategia punta al 50% di base (`target_base_ratio 0.5`), senza skew e senza uscita: in pratica ogni sessione che compra lascia inventario | piano FWD_L_SAFETY_V2 |

Conseguenza: senza una decisione, l'orchestratore si blocca alla prima sessione che compra. È fail-closed, ma
non è autonomo.

## 1. Decisione A — inventario persistente

### 1.1 Alternative

| | Descrizione | Pro | Contro |
|---|---|---|---|
| A1 | **Carry nativo** `INVENTORY_CARRY_SUCCESSION_V1`: un predecessore che termina con sola base residua riceve un certificato `CLEAN_WITH_INVENTORY`; il successore sulla stessa coppia parte da quella base, costo medio, cassa, P&L e fee | nessuna liquidazione; continuità esatta e verificabile; la strategia continua a lavorare l'inventario | tocca Recovery (halt, certificato, verifica predecessore, preflight) e Risk (stato di inizio con inventario) |
| A2 | **Riduzione nativa nella finestra di drain**: durante il drain la Quote Engine quota solo il lato che riduce l'inventario (maker), entro un budget di tempo; il residuo segue A1 o A3 | inventario mediamente più basso alla fine; nessun ordine taker | cambia la strategia (tu hai chiesto di non toccarla ora); non garantisce base zero |
| A3 | **Chiusura del dominio**: l'operatore chiude il dominio con un witness di equity (base al mark dichiarato) e ne apre uno nuovo dichiarato come successore | nessuna modifica nativa | richiede un mark (prezzo) e una decisione umana a ogni chiusura; non autonomo |
| A4 | **Liquidazione automatica** (taker) a fine sessione | semplice | esclusa da te; introduce esecuzione aggressiva non qualificata |

### 1.2 Raccomandazione

**A1**, con A2 come estensione successiva dopo che la ricerca economica avrà definito la strategia. A1 è
strutturale e riutilizzabile: separa ciò che la sessione lascia da come la prossima lo gestisce. Non impone
liquidazioni, conserva tutte le prove ed è indipendente dalla strategia.

### 1.3 Modifiche native richieste (A1), tutte opt-in tramite GENESIS

1. **Halt**: oltre a CLEAN (base 0), un esito `CLEAN_WITH_INVENTORY` quando base > 0 e ordini terminali,
   nessun evento Paper pendente, latch NORMAL, nessuna coda e riconciliazione esatta. Nuovo certificato v5,
   con `inventory_witness` (base, costo medio, cassa, P&L, fee, ultimo top-of-book osservato come mark
   informativo).
2. **Verifica del predecessore** (`_verify_previous`): accetta un v5 solo se il GENESIS del successore
   dichiara `succession_contract=INVENTORY_CARRY_V1` e porta l'Accounting identico al witness. Per tutto il
   resto restano le regole di oggi.
3. **Preflight / observe_shadow**: per una sessione dichiarata carry, un GENESIS con base > 0 non è un
   "effetto": il controllo diventa "nessun ordine, nessun evento Paper, nessuna risposta" più base =
   witness. Il ramo shadow non si arma comunque.
4. **Risk**: `start_risk_session` con inventario iniziale. La baseline di equity richiede un mark: si
   propone il mid del primo snapshot qualificato. I limiti `max_inventory`, `hard_max_base_ratio` e
   `session_drawdown` si applicano dal primo ciclo. Nessun limite viene allargato.
5. **Lineage v2** con `succession_contract_sha256` e `predecessor_witness_sha256`; reader e verificatori
   (streaming replay, offline halt, history inspection) aggiornati insieme.
6. **`paper_failed`**: va chiarito perché il marker lo riporta `true` nel caso HALT_NOT_CLEAN. Se indica un
   Paper inconsistente, il carry deve rifiutarlo. Il prototipo lo registra come fatto osservato.

### 1.4 Invarianti

- I-C1: nessuna liquidazione e nessun ordine aggiuntivo per "chiudere".
- I-C2: l'Accounting del successore è identico al witness, al digit Decimal; nessun reset.
- I-C3: il carry è ammesso solo se la base residua è l'unico fatto non risolto (ordini terminali, nessun
  evento pendente, latch NORMAL, nessuna coda, riconciliazione esatta).
- I-C4: carry solo sulla stessa coppia; cross-symbol solo da flat (§2).
- I-C5: i limiti Risk si applicano all'inventario portato avanti fin dal primo ciclo.
- I-C6: la catena è verificabile offline end-to-end da GENESIS e certificati, come oggi.

### 1.5 Test richiesti prima dell'abilitazione

- **Matrice di accettazione e rifiuto** del certificato v5:
  - ordini non terminali;
  - evento Paper pendente;
  - latch HARD_STOP;
  - coda non risolta;
  - riconciliazione alterata;
  - witness alterato;
  - simbolo diverso.
- **Successore** con Accounting diverso dal witness, per ciascun campo: rifiutato.
- **Crash** fra halt e certificato, fra certificato e lineage, fra GENESIS e lineage: dominio non riprendibile.
- **Differenziale**: domini legacy senza contratto, byte-identici.
- **End-to-end fixture**: fills → carry → churn che riduce l'inventario → CLEAN flat → successione stretta.
- **Mutazioni** per I-C1…I-C6.
- **Qualificazione live**: shadow, poi Paper con consenso, prima di ogni uso pubblico.

### 1.6 Rischi

- Esposizione di mercato fra le sessioni, cioè durante cooldown e rivalutazione: è inventario reale sul
  libro Paper, anche se nessuno quota. Mitigazione: un tempo massimo fra sessioni con inventario e un
  budget di perdita di campagna (§4).
- Mark dell'inventario: va scelto e dichiarato (mid, bid conservativo); influisce su drawdown ed equity.
- Rotazione bloccata con inventario aperto: è voluto (I-C4).

### 1.7 Cosa fa già il prototipo

- `carry_conditions` ricava dai journal nativi le condizioni I-C3.
- `carry_witness` produce il witness verificato, con `eligible_for_native_carry`.
- Il controller in modalità prototipo lo registra nel ledger e si ferma in BLOCKED_INVENTORY.
- I test dimostrano che il preflight nativo rifiuta una partenza con inventario.

## 2. Decisione B — successione cross-symbol (rotazione fra coppie)

### 2.1 Alternative

| | Descrizione | Pro | Contro |
|---|---|---|---|
| B1 | **Nativa in Recovery** `FLAT_USDT_SUCCESSION_V1`: un predecessore CLEAN flat consente un successore su un'altra coppia USDT; si portano quote, P&L e fee, solo il simbolo cambia | un solo dominio; lease e verifica nativi | tocca Recovery (GENESIS, lineage v2, certificato) |
| B2 | **Ledger di successione** sopra domini nativi separati, uno per sessione, come nel prototipo | nessuna modifica a Recovery | la verifica di continuità fra sessioni è del control plane, non di Recovery; nessuna lease nativa fra le sessioni |
| B3 | **Un dominio per coppia** con capitale separato | semplice | capitale duplicato o frammentato; nessuna continuità di portafoglio |

### 2.2 Raccomandazione

**B1** per la produzione. B2 è il prototipo: dimostra la semantica esatta (trasformazione
`ZERO_BASE_SYMBOL_REBIND`) e la verifica end-to-end, e può essere promosso a B1 riusando le stesse
condizioni e gli stessi test. B3 è da scartare.

### 2.3 Invarianti

- I-X1: predecessore CLEAN certificato nativamente e verificato offline.
- I-X2: base 0, costo medio nullo; quote, P&L e fee identici al digit Decimal.
- I-X3: la nuova coppia è qualificata nel registro per la modalità.
- I-X4: Risk e fee configuration del dominio invariati fra le sessioni (V1).
- I-X5: niente root orfane o riusate; il ledger/lineage è l'unica successione.

### 2.4 Test (prototipo, già implementati)

- ETH flat → AAA con P&L e fee portati avanti; ledger verificato dai journal nativi.
- Riga del ledger alterata → quarantena.
- Root orfana → quarantena.
- Successione con saldi diversi → rifiutata.
- Prototipo rifiutato in ogni modalità pubblica.

## 3. Decisione C — consenso multi-symbol

Oggi lo statement nomina ETH/USDT; il runner rifiuta un consenso per altri strumenti prima di qualsiasi
effetto. Proposta: `STARK_ORCHESTRATED_CONSENT_V1`, con chiavi esatte `schema`, `statement` (testo fisso
neutro), `execution`, `symbol`, `instrument_sha256`, `domain_id`, `plan_sha256`, `runtime_manifest_sha256`,
`not_after_wall_ms`, `operator`. Verificatore separato; registro one-shot nativo riusato senza modifiche; il
verificatore legacy resta invariato. Rischio: un consenso troppo generico. Mitigazione: legato a un solo piano,
un solo strumento e un solo dominio; nessun wildcard; nessun rinnovo automatico.
**Raccomandazione:** approvare insieme a B1.

Un'autonomia senza consenso per sessione (consenso di campagna) **non è raccomandata** finché Shadow e Paper
non sono qualificati live. Eventualmente sarà una decisione successiva, con un budget di campagna firmato.

## 4. Decisione D — budget di perdita di campagna

Con il carry, l'esposizione attraversa le sessioni. Proposta: `max_campaign_loss_quote` nella configurazione
della campagna, controllato a ogni rivalutazione sull'equity della catena (cassa + base × mark dichiarato −
capitale iniziale). Raggiunto il limite: STOPPED, senza liquidare. Nessun limite nativo di sessione cambia.
Il prototipo controlla la parte realizzata (P&L e fee) a ogni decisione; il mark richiede la decisione A.

## 5. Decisione E — soglia di attività e finalità economica

- `min_quotable_fraction`: policy operativa per campagna. Riferimento circa 0,8, derivato da ETH. Valori più
  bassi ammettono mercati in cui i limiti nativi vetano spesso: la sessione resterebbe pulita ma senza quote.
- `CONTROLLED_RESEARCH_ONLY` contro `REQUIRE_VALIDATED_EDGE`: la seconda oggi dà sempre NO_SESSION. La
  strategia raffinata entrerà come nuovo valutatore economico (`orchestration/economic.py`), senza toccare
  ranking e gate.

## 6. Ordine raccomandato

1. Decisione A (A1) e B (B1) insieme: sono la stessa estensione del certificato e del lineage (v5/v2).
2. Decisione C con B1.
3. Qualificazione offline completa (sezioni 1.5 e 2.4), poi Shadow live ETH, poi Paper live ETH con consenso,
   poi una seconda coppia che superi il gate di attività.
