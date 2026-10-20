# Mappa e scelte di riuso

```mermaid
flowchart TD
 META[Metadata pubblici: token ID e pair index] --> PLAN[Piano e hash: universo, registro, finestre, costi, budget]
 PLAN --> RAW[L2 snapshot, BBO, trades: raw e clock distinti]
 RAW --> JOURNAL[DurableJournal SQLite, checkpoint, manifest, seal]
 JOURNAL --> BUILD[Builder verificato e replay causale]
 BUILD --> V2[Statistica V2 nativa e Shadow non operativo]
 V2 --> SEL[Decision layer V2 distinto: candidato e scenario economico]
 SEL --> REG[Registry e receipt codice/profilo]
 REG --> PORT[Portfolio, capitale per coppia disgiunto]
 PORT --> U1[U1 e Risk nativi]
 U1 --> OMS[OMS, Paper locale, Accounting, Journal]
 JOURNAL --> DIAG[Diagnostica osservabilità, nessuna autorità]
 BUILD --> COMP[Confronto V1 sullo stesso dataset, solo diagnostica]
```

| Componente | Decisione di questo lavoro | Evidenza / limite |
|---|---|---|
| Discovery identità | REUSE | Identità mainnet, pair index, token IDs e USDC esatti; nuovo --coins sceglie solo fra metadata ammessi |
| Plan/preflight | REUSE | Timeline, regime, cap aggregati, classificazione e ipotesi prima dei dati |
| Runner HL | ADAPT | Telemetria clocks/CPU/RSS/coda; Q01 fail-closed e warm-up Q08 dopo idle; universo e risorse espliciti |
| L2SnapshotBook / ResearchChannels | REUSE | Full replacement, strict-band witness, ID e duplicati originali |
| Native Evidence e V2 | REUSE | Stesse tre griglie, scadenze, CI, blocchi, missing, censura e prerequisiti |
| Diagnostica | ADD | Modulo offline separato, non parte della decisione o autorizzazione |
| Classifier HL | REUSE + dati pilota | Un claim HYPE verificato, tutti gli altri UNKNOWN; versioni immutabili |
| Selection V2 / Registry | REUSE | Scenario U1 separato, source/profile receipt e processing-time veto |
| U1/Risk/OMS/Accounting | REUSE | Nessun cambiamento produttivo; E2E due coppie e FULL |
| SQLite/Journal/checkpoint | REUSE | Manifest/seal verificati; prefissi crash non promuovibili |
| Auto-resume Research | UNKNOWN / non disponibile | Un anchor per processo; nessuna ripresa qualificata dopo crash |
| Profili aggregati | UNKNOWN / proposta ADD futura | Geometria esplorativa, non metrica nativa qualificata |
| MEXC/CCXT | REUSE dipendenza corrente | Import accoppiati; separazione futura degli helper, nessuna riscrittura ora |
| Gateway live / SDK signing | Fuori perimetro | Non introdotto né richiesto per public data/local Paper |

Il primo cambiamento riguarda runner Research, diagnostica e test; Q09 estende il wiring HL come descritto sotto.
Q09 adatta inoltre tre confini HL: helper discovery dell'universo congelato,
header/factory della Campaign e runner Paper. Il driver Market Data, formule
native V2, motore selection, U1/Risk/OMS/Accounting/Recovery/MEXC restano invariati.
Il feed e il warm-up Paper osservano esclusivamente i coin preregistrati, con
nuova verifica metadata; nessun allargamento a100 feed.
La nuova firma prepare aggiunge soli keyword opzionali, default precedenti conservati.

Grafo import conservativo in STRUCTURE_EVIDENCE.json: include anche import locali
a funzioni che il percorso HL non chiama. In particolare research_evidence importa
validated_mexc, che importa ccxt.pro; non istanzia un exchange all'import. Il
profilo HL resta dipendente dal packaging CCXT installato. Non inferire una
connessione o uso di credenziali dalla sola presenza di un import.

Il trust boundary è locale: piano/registry/receipt e filesystem sono revisionabili
ma non autenticano cryptograficamente i dati del mercato. Manifest e clock provano
coerenza dei byte registrati con il protocollo locale, non tempo fidato o assenza
di perdita non osservata nel feed. Paper non è riconciliazione di ordini venue;
un gateway decentralizzato live richiederebbe un incarico e qualifica distinti.
