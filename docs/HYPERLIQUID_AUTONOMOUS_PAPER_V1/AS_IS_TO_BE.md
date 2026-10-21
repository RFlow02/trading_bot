# AS-IS → TO-BE, congelato prima delle modifiche produttive

Baseline master: `07b461f5dd01c0ad3ec2fce58cf5fb81f32320fb` (2026-10-20).
Feature: `feature/hyperliquid-autonomous-paper-v1`. Revisione successiva:
`review/hyperliquid-autonomous-paper-v1`, derivata dalla feature, senza merge master.
La FULL baseline gira su copia immutata; confronto finale per identità, non conteggi.

| AS-IS verificato | TO-BE | Riuso / limite |
| --- | --- | --- |
| spotMeta → HyperliquidSpotInstrument; collector REST pubblico | Universe completo, esclusioni, candidate allocation | Identità token/pair index e discovery_policy esistenti; nessuna inferenza dai nomi |
| Observer e Selector V1/V2 acquisiscono MEXC | Un feed condiviso L2/BBO/trades, profili nativi e ranking V1 | pair_metrics_updated/build_pair_profile/select_pairs; V2 resta shadow e non autorizza sessioni |
| Pipeline HL offline con Quote/Risk/OMS/Paper/Accounting | Ingresso di policy pura U1, H1 e tradizionale selezionabili | Unico run_paper_decision_cycle, nessun secondo OMS |
| KAMA chiusa e H1 pure già presenti | U1-Faithful 10+10 bande, close 15m, spacing 1% | KAMA20/75, quote/base liberi per nuovi ordini; preservare quelli ancora eleggibili |
| InstrumentRegistry presume Instrument MEXC USDT | Parser strumento iniettato esplicitamente per HL | Default legacy invariato, capability deny-by-default e pin dei sorgenti |
| Sessione HL singola, journal JSON in memoria | Portfolio con budget partizionati, native DurableJournal e recorder verificabile | Non sommare tre copie dell'intero capitale; no rotazione/liquidazione automatica |
| Replay e recovery Paper sofisticati ma non ripresa live HL | Replay causale di discovery/selection/decisioni; crash/gap fail-closed | Nessuna ricostruzione inventata di fill nel gap; nessun reset occulto del capitale |
| Soglie Risk MEXC 100ms | Profilo HL esplicito, cadenza misurata, stato sperimentale | Nessun rilassamento dei default MEXC e nessun claim di calibrazione da smoke breve |

## Sequenza di commit

M1 universo/discovery; M2 observer/Selector; M3 feed/recorder; M4 U1;
M5 orchestrazione/portfolio; M6 esecuzione conservativa; M7 replay/report;
M8 CLI/smoke pubblico; M9 FULL/qualificazione. Ogni milestone avrà test e stato
DONE/PARTIAL/OPEN; il numero di coppie ammesse può correttamente essere zero.
La revisione finale avrà sonde avversariali e correzioni con evidenza red/green.

## Contratti da preservare

Solo endpoint pubblici di market data. Nessun wallet, signer, chiave, account o ordine
venue. ALO unsigned è una verifica locale, non un invio. Risk e registry non vengono
saltati. Total inventory, executable capacity e disponibile restano distinti.
Gli ordini esistenti conservano riserve anche durante cancel pending. V2 non promuove
strumenti. Una shortlist non è un permesso. MEXC resta il default del percorso legacy.
I dataset sintetici sono esclusivamente fixture dichiarate, mai evidenze di ammissione
di una campagna pubblica. Le soglie HL nuove sono esplicite ed esplorative, non soglie
MEXC trasferite. Multi-day readiness richiede limiti di risorse e arresto verificati;
una smoke breve non equivale a una campagna multi-day completata.
