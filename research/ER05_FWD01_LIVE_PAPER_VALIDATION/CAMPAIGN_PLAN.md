# ER05-FWD-01 — Piano della campagna

Ogni passo richiede un'autorizzazione esplicita dell'utente. Nessuno parte automaticamente dal precedente.

## Due binari

| Binario | Cosa produce | Cosa non può produrre | Pronto? |
|---|---|---|---|
| **P — cattura prospettica più replay offline** | Sessioni indipendenti e nuove; economia simulata con la pipeline congelata e riproducibile (forchetta `X0`, scenari di timing); qualità del feed; evidenza REST sugli `X0` | Tempi reali del nostro software in ciclo chiuso; fill reali | **Sì**, con lo strumento E2A qualificato (G9 facoltativo) |
| **L — Paper live supervisionato** | Qualificazione operativa e tempi reali del percorso completo; evidenza durevole di una sessione live; economia Paper in uno scenario di latenza dichiarato | Fill reali, coda, impatto; un timing di venue confrontabile con E3B-4 (circa 2,5 s di latenza effettiva, vedi G4) | **No**: richiede G1–G5 e G8 |

## Sequenza raccomandata

1. **FWD-01P-0 — Freeze.**
   - Approvazione del binario P e congelamento di `PROTOCOL.json` (`FREEZE.json` con SHA256 e i 4 slot UTC).
   - Controllo offline `capture.py --check` della configurazione.
   - Costo: meno di un'ora.
2. **FWD-01P — Quattro sessioni di cattura**, 2 h ciascuna, quattro giorni diversi, slot ruotati 00, 06, 12, 18 UTC.
   - Costo per sessione: 2 h di cattura (con operatore disponibile ma non necessariamente presente), circa 1,4 GB grezzi, circa 3 GB
     di catalogo, circa 1,5 h di replay CPU, analisi in minuti.
   - Totale: circa 4 giorni di calendario, circa 18 GB di disco.
3. **FWD-01C-P — Riproduzione e analisi.**
   - Replay deterministici ripetuti (due hash seed).
   - Forchetta `X0`, scenari di timing, test RCA ed EXE.
   - Decisione economica dopo 4 sessioni valide.
4. **Binario L, solo se ancora utile dopo P.**
   - G1–G5 e G8: circa 8–12 giornate di sviluppo, con autorizzazioni per le modifiche agli owner.
   - Poi FWD-01A (30 min, ETH, operatore presente), FWD-01B-L (≥ 4 × 30–45 min) e FWD-01C (riproduzione).

Il binario P viene prima per una ragione semplice. La domanda economica principale è se le perdite si ripetono fuori da E2A, e P vi
risponde con codice già qualificato, a costo e rischio quasi nulli. Il binario L costa due settimane di lavoro su contratti frozen
della recovery e, con la latenza effettiva di circa 2,5 s, darebbe un'economia meno confrontabile.

Se P mostra ECONOMIC_FAILURE o NO_DEMONSTRATED_EDGE, il binario L perde gran parte del suo valore per questa strategia: qualificare
l'operatività live di una strategia senza edge non riduce l'incertezza che conta.

## FWD-01A (binario L): scopo e svolgimento

- **Durata.** 1800 s di finestra di apertura con cadenza 1000 ms; poi drain nativo, halt, chiusura.
- **Prima di partire.** Q0 nuova; bootstrap ≤ 120 s; readiness; preflight nativo unico; consenso monouso legato a piano e runtime.
- **Scopo.** Verificare:
  - funzionamento solo Paper;
  - timestamp;
  - cattura dei frame;
  - Risk e OMS;
  - integrità dell'evidenza;
  - arresto automatico;
  - generazione del report e della riproduzione offline.
- **Economia.** Riportata come secondaria e SCENARIO_DEPENDENT.

## Stime di risorse per il binario L (30 min ETH)

| Voce | Stima | Fonte |
|---|---|---|
| Frame | ~37 000 righe, ~113 MB | Rate D1.4B-4 |
| Journal SQLite e `trial_evidence` | ≤ 64 MiB per piano; da misurare in FWD-01A | Bound del piano |
| REST | ~25 richieste (Q0, metadata, bootstrap, chiusura) su 64 | `public_rest.py` |
| Memoria del driver | ≤ 8 MiB di frame in coda; ID dei trade ≤ 8 MiB | `mexc_causal_driver.py` |
| Durata totale | ~35 min, inclusi bootstrap e chiusura | Piano |
