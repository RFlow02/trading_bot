# Hyperliquid autonomous Paper — revisione prima del merge

Baseline master: `07b461f5dd01c0ad3ec2fce58cf5fb81f32320fb`.
Feature pubblicata e riesaminata: `8e2fa998ccf96dcd5eda9bb8b8fe84970c253d02` (`feature/hyperliquid-autonomous-paper-v1`).
Branch di revisione: `review/hyperliquid-autonomous-paper-v1`, discendente dalla
feature finale. Nessun merge master. Il rapporto feature rimane storico; questo
documento descrive le correzioni successive.

Sono stati corretti 14 finding (2 HIGH, 12 MEDIUM), con 13 riproduzioni RED sul
commit feature immutato, 26 nuovi test raccolti dal runner e prove supplementari.
[FINDINGS.md](FINDINGS.md) distingue riproduzioni, analisi statica e limiti.
Nessuna gravità CRITICAL attribuita senza prova. La receipt consente solo un
trial locale Paper con sorgenti/profilo corrispondenti e V1 ammissibile; non
abilita account, signer o gateway. Non è una dichiarazione production-ready.

## Esito verificato

FULL ufficiale finale: **4512 test, 4509 ok, 3 skip**, 273 moduli, nessun FAIL,
errore di fixture o identità. Tutte le 4462 identità master iniziali e le 4486
identità feature sono presenti con lo stesso esito; nessun test legacy cambiato.
50 nuovi test rispetto a master, di cui26 di revisione. Sorgenti congelati durante
FULL; source_changed=[]; receipt emessa dopo PASS. Evidenze e identità complete
sono in [TEST_EVIDENCE.md](TEST_EVIDENCE.md) e EVIDENCE.

Report e traiettoria identici tra processi con PYTHONHASHSEED 0 e 12345, inclusi
417 record, due coppie sintetiche e 4 eventi fill. Mille fill parziali di componente
mantengono residuo dell'identità contabile zero. Sono prove di correttezza locale,
non di frequenza di fill o rendimento sul mercato.

## Componenti e dipendenze

| Componente | Decisione | Prova / limite |
| --- | --- | --- |
| Discovery/identità/token/pair index | ADAPT | Metadata ufficiali, sparse index, esclusioni motivate; stato listing UNKNOWN non promosso |
| Market observation/MarketState | ADAPT | Snapshot full replace, BBO separato, clock receive/exchange/process; epoch e invalidazione |
| Pair metrics/Selector V1 | REUSE | Stesse formule, 7 gate e ranking; assunzioni HL esplicite, nessun gate legacy indebolito |
| Selector V2 | UNKNOWN per qualificazione HL | Shadow NOT_ASSESSABLE: protocollo multi-window/categorie/regimi non ancora qualificato, nessuna promozione |
| Quote Engine tradizionale U2 | REUSE | Formule/default MEXC invariati; target HL compatibile con cap Risk; alias TRADITIONAL |
| U1 / H1 policy | ADD / ADAPT | U1 chiusa15m e bande canoniche; H1 ownership immutabile e pool Decimal; prove sintetiche |
| Risk / projected capital / OMS / execution ledger | REUSE | Stesso core e guardie; policy ingress dedicato preserva firma legacy |
| Portfolio / instrument registry | ADAPT | Parser iniettato, bucket disgiunti, receipt deny-by-default e shortlist congelata |
| Paper FIFO maker-only | REUSE | Latenza di conoscibilità e queue stress espliciti; posizione reale in coda UNKNOWN |
| Accounting | ADAPT solo HL | Token ricevuto, fee/rebate con segno, costo storico esatto; saldi eseguibili coerenti |
| DurableJournal / SQLite / SessionLease | REUSE | WAL/sync nativi, owner thread unico, dominio esistente non resettabile |
| Recorder / replay / CLI | ADD | Streaming read-only, hash, budget; confronto intera traiettoria; sorgenti e clocks registrati |
| RecoveryCoordinator operativo HL | UNKNOWN / ADD futuro | Nessuna ripresa automatica da dati incompleti; ricostruzione offline e fail-closed disponibili |
| Gateway Hyperliquid live | ADD futuro | Assente; dipendenze signing/coincurve/SDK non necessarie a questo percorso |

La dependency map resta in [AS_IS_TO_BE](../HYPERLIQUID_AUTONOMOUS_PAPER_V1/AS_IS_TO_BE.md)
e nel [report feature](../HYPERLIQUID_AUTONOMOUS_PAPER_V1/REPORT.md). Nessun
REPLACE totale necessario: il controllo passa sempre per i moduli nativi.

## Stato milestone dopo revisione

M1 discovery DONE nello smoke; M2 V1 DONE nel perimetro pubblico negativo e
sintetico positivo, V2 PARTIAL/NOT_ASSESSABLE. M3 feed/recorder DONE per smoke
limitato, recovery dei gap OPEN. M4 U1 e H1 DONE sui casi integrati/di componente
dichiarati. M5 wiring e partizione DONE su due strumenti sintetici. M6 fee/rebate,
partial/cancel, proprietà maker-only, ordine temporale e quarantena DONE nel
modello; calibrazione probabilità queue/fill e ripresa dopo crash OPEN. M7 replay
e report DONE sui dataset verificati, nessun edge economico provato. M8 CLI DONE
per osservazione pubblica e simulazione locale; campagna multi-day non completata.
M9 FULL e identità DONE. Questi stati non trasformano le parti OPEN in readiness.

## Economia e microstruttura

U1 usa anchor=min(KAMA20,KAMA75) da close contigue15m e spacing=ultimo close
chiuso*1%; 10 BID/10 ASK. Nuove quantità dividono quote/base liberi; ordini già
finanziati sono mantenuti una volta per prezzo canonico. Nessuna individual TP
in U1. H1 mantiene TP per lotto e la semantica della policy nativa; U2 usa il Quote
Engine tradizionale. Confronti sono controfattuali sugli stessi frame, non replay
esatti se cambia la policy o il queue multiplier.

Fee nello scenario predefinito4bp: assunzione esplicita, nessun account interrogato.
Rebate negativo è un parametro sintetico; fee positive cumulative non vengono
sottratte nuovamente dal PnL. Mark a ultimo BBO/snapshot osservato, senza costi di
uscita impliciti; benchmark cash e buy-and-hold a mid non sono ritorni eseguibili.
Drawdown su campioni conosciuti nell'ordine ricevuto, non massimo intrabar.
Markout da mid pubblico e fill simulati, con orizzonte/lag e censura espliciti;
proxy di trade pubblici nel selector distinti dagli own fill Paper. L2 non identifica
queue position, fill probability o adverse selection dei nostri ordini reali.

Accettazione economica futura: protocollo pre-registrato su finestre disgiunte e
regimi, fee realistica, queue/latency sensitivity, net PnL/alpha/drawdown e intervalli
di incertezza; confronto U1/H1/U2 con identico universo/capitale/input. Nessun
rendimento inventato e nessun ML/RL introdotto per aggirare il problema.

## Pubblico, recovery e sicurezza

Vedere [PUBLIC_SMOKE.md](PUBLIC_SMOKE.md), [SECURITY_RECOVERY.md](SECURITY_RECOVERY.md)
e [ROLLBACK_AND_NEXT_STEPS.md](ROLLBACK_AND_NEXT_STEPS.md). Reti di market data
e modalità di esecuzione sono distinte: mainnet pubblico alimenta soltanto Paper
locale. Testnet non è fallback; ordini remoti/signature/wallet non sono disponibili.

Il profilo freshness5s resta conservativo rispetto a parte della cadenza L2 misurata
circa 5.4s e può produrre zero ammissioni. Non è stato allargato per ottenere tre
coppie; calibrazione di cadenza/feed e scelta del budget di rischio restano una
decisione di campagna con nuove evidenze. Una receipt codice non sostituisce
profondità/capability/gate della singola finestra.
