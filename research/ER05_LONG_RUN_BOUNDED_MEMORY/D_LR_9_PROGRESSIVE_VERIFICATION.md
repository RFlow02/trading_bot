# D-LR-9 — Verifica progressiva: halt limitato senza indebolire la verifica

**Richiesta dell'utente** (2026-10-16): fare in modo indipendente l'ottimizzazione dell'halt, senza aspettare di vedere se l'halt O(storia) rientra nel budget del Clock multi-epoch.

**Branch e base:** `halt-incremental-verification`, da `master` `0bf9ecd`. È indipendente da `multi-epoch-clock` e `fwd-l-v4-profile`; l'integrazione avverrà dopo le rispettive qualifiche.

## Problema

L'halt pulito v4 rifà il replay streaming completo da GENESIS (D-LR-4/D-LR-8): circa 3,1 ms per ciclo, 312 s a 100 000 cicli. È la verifica indipendente che il certificato attesta, quindi non va tolta. Va spostata.

## Design

**Stessa verifica, resa riprendibile.** `streaming_replay.StreamingVerifier` è il corpo di `replay_journal` spezzato in passi:
- `__init__`: schema, integrità SQLite, GENESIS;
- `advance(max_records)`: i record committati dopo l'ultimo verificato, con la stessa validazione per riga, la stessa macchina a stati, lo stesso controllo dell'indice e lo stesso seal; i checkpoint vengono applicati quando sono raggiunti;
- `finish()`: coda, conteggio dell'indice e risultato.

`replay_journal` è ora il verificatore eseguito in una sola chiamata. I test mostrano esiti identici a quelli in un colpo solo, avanzando a passi casuali, in v3 e v4.

**In sessione** (`advance_verification`, opt-in, solo v4, solo fra cicli):
- il verificatore usa una propria connessione in sola lettura e propri owner;
- legge solo byte committati e riesegue ogni transizione una volta, da GENESIS;
- non tocca gli owner live e non entra mai nella sezione D→completion;
- un fallimento è terminale: il coordinatore va in HALTED, con quarantena `VERIFICATION_FAILED` e nessun retry.

**All'halt:**
1. il verificatore finisce la coda non ancora verificata (al massimo i record dell'ultimo ciclo);
2. l'intero file viene riletto: schema, `PRAGMA integrity_check` e ogni riga (`journal_seal`). Deve risultare identico byte per byte a ciò che il verificatore ha rigiocato, quindi nessun record verificato può essere cambiato dopo;
3. seguono gli stessi confronti di prima: live = replay, witness, riconciliazione MATCH, seal nel certificato.

**Default invariato.** Senza chiamate progressive l'halt fa il replay completo, come oggi.

**Garanzie mantenute:**
- ogni record viene verificato con la riesecuzione completa delle transizioni, esattamente una volta;
- i byte certificati sono quelli verificati, perché la rilettura finale è obbligatoria;
- il certificato è **identico** a quello dell'halt con replay completo (test sui gemelli);
- le manomissioni di un record già verificato sono rilevate due volte: dal prefisso verificato della sessione, per le scritture esterne, e dalla rilettura finale, anche da sola (test con l'altro controllo disattivato);
- il controllo negativo mostra che, senza la rilettura finale, un journal modificato verrebbe certificato.

**Costo spostato:** il replay, ~3 ms per ciclo, passa dall'halt allo slack fra un ciclo e l'altro, fuori dalle deadline. All'halt restano la coda e una rilettura dei byte, O(byte) ma senza transizioni.

## Collegamenti

| Punto | Opt-in |
|---|---|
| `RecoveryCoordinator.advance_verification(max_records=None)` | chiamata esplicita fra cicli |
| Runner `run_mexc_supervised_paper` | `owner_inputs.progressive_verification: true`, ammesso solo con checkpoint 4; chiamato dopo un ciclo `CONTINUE`/`SKIPPED`, prima della prossima scadenza |
| Fixture temporizzata | `run(..., progressive=True)`; la verifica gira dopo la riga del ciclo, con tempo registrato a parte (`verification_ms`) |
| `lr_bench.py` | `--progressive-verification`: costo per ciclo (`verify_ms`, fuori da `loop_ms`) e costo della verifica all'halt (`halt_verification`) |

Le misure sono in `D_LR_9_RESULTS.md`, dopo i benchmark.
