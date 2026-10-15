# ER05-SIM-01 — Tabelle

Generato da `present.py`. PRIMARY E3B-4, catalogo E2A. Tempi in ms, tutti nel dominio exchange (identificati senza scenario). Una sola acquisizione di due ore; descrittivo.

## A. Allineamento book–trade

### A1 Posizione di ogni print rispetto al top che Paper possiede in quell'istante

| Mercato | Print | Al touch | Oltre il touch | Dentro lo spread | Oltre il touch opposto | Dentro + opposto | Top di Paper più vecchio di 1000 ms |
|---|---:|---:|---:|---:|---:|---:|---:|
| APR | 847 | 250 (29.5%) | 244 (28.8%) | 341 (40.3%) | 12 (1.4%) | 41.7% | 0.0% |
| PAID | 718 | 311 (43.3%) | 214 (29.8%) | 190 (26.5%) | 3 (0.4%) | 26.9% | 0.0% |
| SMART | 3625 | 1739 (48.0%) | 1826 (50.4%) | 49 (1.4%) | 11 (0.3%) | 1.7% | 0.0% |
| ETH | 18307 | 7533 (41.1%) | 771 (4.2%) | 3869 (21.1%) | 6134 (33.5%) | 54.6% | 0.0% |

Owned top e ticker top danno conteggi identici (TABLES non li ripete): le due sorgenti non sono indipendenti.

### A2 Riflesso del trade nella depth al suo livello (finestra 2000 ms)

| Mercato | Riflesso | Non diminuito | Nessun aggiornamento | Livello assente prima del trade | Ritardo del riflesso p10 / mediana / p90 / max | Nessun aggiornamento ÷ print su livello esistente |
|---|---:|---:|---:|---:|---|---:|
| APR | 443 | 18 | 0 | 386 | 14 / 57 / 90 / 104 | 0.0% |
| PAID | 504 | 8 | 0 | 206 | 12 / 48 / 94 / 113 | 0.0% |
| SMART | 3549 | 15 | 0 | 61 | 13 / 54 / 92 / 105 | 0.0% |
| ETH | 4909 | 2009 | 1328 | 10061 | 31 / 97 / 1097 / 1998 | 16.1% |

### A3 Pubblicazione

| Mercato | Ritardo di pubblicazione dei trade (mediana / p90) | Intervallo tra pubblicazioni della depth (mediana / p90) |
|---|---|---|
| APR | 66 / 89 | 100 / 201 |
| PAID | 28 / 90 | 100 / 101 |
| SMART | 54 / 92 | 100 / 200 |
| ETH | 96 / 97 | 100 / 100 |

## B. Impatto dei nostri ordini

| Mercato | Fill | Fill ÷ print (mediana) | Fill che assorbono l'intero print | Ordine ÷ quantità al touch (mediana) | Ordine ÷ livello al nostro prezzo all'arrivo (mediana) | Arrivi su livello vuoto | Notional in sweep accorciati | Spostamento medio della fine sweep (bps) | C dei fill accorciati (USDT) | Limite statico della distorsione di C (USDT) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| APR | 55 | 1.00 | 78.2% | 4.13 | 3.40 | 86.8% | 59.8% | 36.13 | -6.05 | 4.38 |
| PAID | 42 | 1.00 | 78.6% | 44.24 | 2.04 | 86.6% | 90.2% | 28.20 | -12.17 | 2.61 |
| SMART | 169 | 1.00 | 87.0% | 31.42 | 4.69 | 84.1% | 63.8% | 14.60 | -0.25 | 1.36 |
| ETH | 1686 | 0.40 | 32.9% | 0.03 | 0.06 | 62.7% | 34.2% | 0.26 | -2.23 | 2.32 |

## C. Completezza

| Controllo | Esito |
|---|---|
| Trasporto e recorder della cattura (stato COMPLETE, recuperi 0, breaker 0, eventi persi 0, rifiutati 0) | **PASS** |
| Coerenza trade–depth (A2, nessun aggiornamento ≥ 10% dei print su livello esistente) | **MATERIAL** |
| Completezza del feed dichiarata dalla cattura | NOT_QUALIFIED |

## D. Coerenza dei reject maker

| Mercato | Arrivi | Rifiutati | Top usato da Paper (owned / ticker / ?) | Entrambe le sorgenti fresche | Disaccordo | Owned e ticker in disaccordo sull'incrocio | Fill entro 100 ms dall'arrivo | Loro P&L (USDT) | Quota del |P&L| |
|---|---:|---:|---|---:|---:|---:|---:|---:|---:|
| APR | 5604 | 5 | 4299 / 1305 / 0 | 5556 | 0 | 0.0% | 9 | -4.20 | 16.5% |
| PAID | 13657 | 6 | 13271 / 386 / 0 | 13657 | 0 | 0.0% | 1 | -0.21 | 1.1% |
| SMART | 12015 | 222 | 8947 / 3068 / 0 | 11677 | 0 | 0.0% | 6 | -0.01 | 0.4% |
| ETH | 7958 | 1140 | 7781 / 177 / 0 | 7958 | 0 | 0.0% | 4 | -0.19 | 1.1% |

## Verdetti preregistrati

| Audit | Verdetto | Mercati oltre soglia |
|---|---|---|
| A allineamento book–trade | **MATERIAL** | APR, ETH, PAID |
| B impatto | **MATERIAL** | APR, ETH, PAID, SMART |
| D reject maker | **MINOR** | — |
| C completezza | trasporto **PASS**, contenuto **MATERIAL** | ETH |

**Esito complessivo: `REQUIRES_MODEL_CORRECTION`.**
