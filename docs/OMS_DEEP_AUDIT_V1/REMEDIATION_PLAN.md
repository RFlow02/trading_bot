# Piano incrementale, rischi e rollback

Questo è un piano diagnostico da approvare. Nessun intervento elencato è implementato. La baseline MEXC qualificata resta congelata; introdurre profili, schema e adapter nuovi con default legacy invariati.

## Priorità e dipendenze

| Fase / finding | Intervento candidato | Probabilità / capitale / esecuzione | Complessità e regressione | Gate quantitativo |
| --- | --- | --- | --- | --- |
| P0 O01/O06/O11 | Specificare ownership, rete/account, intent/attempt/outcome e holds; DTO separato dal lifecycle legacy | Timeout/restart inevitabili nel modello distribuito, frequenza ignota; alto rischio capitale se continuazione ingenua | Alta; schema e persistenza; nuovo modulo senza riaprire Coordinator legacy | Fault matrix completa: zero PLACE incompatibili con esposizione incerta; mismatch ambiente sempre veto |
| P0 O04/O07 | Contratto canonico termini e maker-only prima Risk; serializer unsigned verificabile | Rounding/TIF riprodotti; può aumentare costo/aggressività | Media; default MEXC preservati | 100.000 casi di griglia e conflitti TIF: nessun incremento termini dopo gate, nessun fallback taker |
| P0 O05 | Ledger fill e fee reali scoped, token e rebate | Errore parser riprodotto; saldi/P&L potenzialmente errati | Alta; non cambiare formule Paper congelate | Saldi e cashflow esatti in fixture multi-token; REST/WS stesso evento unificato una sola volta |
| P1 O02/O03/O10 | Ingestion envelope durevole con dedup e tentativo | Duplicazioni plausibili, frequenza non misurata; preservare esiti correnti | Media; alta se si cambia genericamente la state machine | Tutte le permutazioni su 2 cancel, 2 fill e duplicate; restart ed eviction non cambiano ledger finale |
| P1 O01 | Reconciliation ordini/fill/saldi e attività esterna prima resume | Alta criticità di capitale; nessuna prova di completezza attuale | Alta; policy operatore necessaria | Omissione, paginazione, saldo esterno e clock inconsistente restano unresolved; nessuna adoption o assenza inventata |
| P1 O08 | Scheduler seriale con priorità cancel, batch per item, limiter account/IP/inflight | Frequenza burst ignota; cancellazioni devono avere budget | Media-alta; rischio starvation e reorder | Un'ora di fake load con rate limit/partial batch; holds conservati; queue bounded e allarmi deterministici |
| P2 O09 | Formalizzare fail-stop per ogni ingresso e fase post-mutazione | Errore preparazione riprodotto ma wrapper protegge | Bassa-media; non introdurre rollback remoto | Fault a ogni append, ID allocation, route e feedback: arresto e prefisso consistente |
| P2 O08 | Ottimizzare diff solo dopo profilo | Alto N sintetico costoso; pochi livelli contenuti | Media; tie-break e partial semantics | Equivalenza e benchmark alternati descritti in PERFORMANCE |
| P3 | Hysteresis, latency realism, queue calibration | Beneficio economico SUSPECTED | Media-alta; rischio overfitting | Holdout temporale, fee reali, markout e turnover; nessun rendimento assunto |

Dipendenze: identità/ownership → journal outbox e termini canonici → fee ledger/envelope → fake reconciliation → scheduler → read-only shadow qualificato. Testnet richiede un incarico successivo e controlli manuali; mainnet non è una conseguenza automatica di testnet o test verdi.

## Contratti di sicurezza decentralizzata

- Rete, account address consultato, signer address e strumento devono avere binding esplicito e persistente; paper non possiede un signer. Le chiavi non devono entrare nel journal o negli errori. Il processo di trading non deve avere autorità implicita di approval/referral/trasferimento.
- Il signer serializza nonce e payload autorizzati e gestisce scadenza; un timeout non libera l'intento. EIP-712 e costruzione payload vanno qualificati con vettori ufficiali pubblici prima di usare qualsiasi segreto. [Signing ufficiale](https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/signing).
- Occorre una procedura operativa per arresto, cancellazione degli ordini, verifica del conto e revoca agente. Non riusare automaticamente un vecchio agente dopo revoca/pruning; la gestione rimane una decisione umana, nessun wallet creato qui.
- CCXT è candidato, non obbligatorio né pronto senza facade. Il runtime importa CCXT e ha cryptography; coincurve e SDK ufficiale non sono installati. Il sorgente CCXT offre fallback cryptography per secp256k1; ciò non è un test di firma. L'SDK ufficiale aggiungerebbe dipendenze da qualificare su 3.14.7: nessuna necessità dimostrata di installarlo o di aggiungere coincurve solo per i DTO/fixture. [Dipendenze SDK](https://github.com/hyperliquid-dex/hyperliquid-python-sdk/blob/master/pyproject.toml), [CCXT fallback](evidence/ccxt_base_exchange.py.txt#L1674-L1742).

## Regressioni da preservare

Total inventory ≠ executable capacity ≠ available balance; riserve pending attive; exact Decimal fill/no overfill; reason strings; cooldown e gate precedence; partial-covered KEEP; cancel-first replace; ID retry immutabile; due clock separati; single owner; fail-stop senza rollback fittizio; lease/root dominio; HALTED terminale nel Paper. Il nuovo reconciler non può approvare un dominio precedente inventando saldo iniziale o assenza ordini.

Ogni candidato deve avere feature/profile esplicito, confronto con baseline congelata, suite completa offline e prove negative. Migrazione journal versionata con fixture preesistenti; nessun reader vecchio deve interpretare un evento nuovo come esito confermato. Performance ed edge si misurano separatamente dalla correttezza.

## Rollback

Per questi due branch diagnostici il rollback è non integrarli o rimuovere il relativo commit documentale; non esiste modifica runtime da disattivare. Per eventuale implementazione futura: spegnere nuovi PLACE, mantenere osservazione/cancel/reconciliation, preservare journal e holds, verificare gli ordini autorevoli e l'inventario residuo. Solo dopo stato noto e compatibilità dello schema riavviare un profilo precedente. **Un revert Git o la revoca della chiave non cancellano ordini già accettati.** Non eliminare database o azzerare saldi per rendere possibile il rollback.

## Decisioni umane ancora necessarie

1. Account/subaccount dedicato e policy sulle operazioni manuali; nessuna assunzione di conto esclusivo senza conferma.
2. Strumenti spot e quote asset consentiti, fonte/versione metadata e fee account-specifiche.
3. Budget capitale, massima esposizione incerta, numero livelli, limiti cancel/PLACE e durata ammissibile di un pending.
4. Custodia signer, responsabile di revoca, autorità di emergenza e procedura fuori processo.
5. Regola per ordini esterni: bloccare, osservare o adottare con evidenza; mai adozione implicita.
6. Dataset e ledger storici necessari per confermare o smentire cause degli episodi di esecuzione citati, attualmente NOT EVIDENCED.
7. Soglie economiche e criteri holdout; queue-free fill proxy non basta a decidere un edge.
8. Approvazione separata dell'implementazione e poi dell'eventuale testnet; nessuna autorizzazione mainnet implicita.
