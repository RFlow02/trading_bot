# ER05-C — Addendum 1 al protocollo (prima dell'esecuzione)

Scritto e sottoposto a hash **prima** di eseguire qualsiasi ciclo di replay. Nessun outcome (decisioni, ordini,
fill, saldi) era stato osservato. Motivo: un controllo dei soli dati di timing e del codice sorgente, privo di
outcome economici.

## Qualification effettiva della sessione

`PROTOCOL.md` indicava `summary.json → supervised_diagnostics.clock_selection.qualification`. Il codice che ha
prodotto la cattura (`research/run_mexc_supervised_shadow.py`) installa invece la dichiarazione di disciplina
locale: `q = replace(q, local_drift_ppm=plan['clock_discipline']['local_drift_ppm'])`. Restituisce poi quella `q`
al resto della sessione e la registra come `local_discipline_declaration`.

**La qualification operativa della sessione originale è quindi `local_discipline_declaration`**: stesso sample,
anchor, expiry, quantizzazione, skew e drift exchange, con `local_drift_ppm = 100`. ER05-C usa questa. La
selection grezza (`local_drift_ppm = None`) è conservata nella traccia soltanto come riferimento.

Osservazione sui dati, senza outcome: rispetto all'anchor, l'offset wall − monotonic delle 14 956 osservazioni
di clock del file va da −0,022 a −5,801 ms. Con tolleranza fissa di 5 ms e senza drift locale dichiarato, una
decisione verso la fine supererebbe la soglia. La dichiarazione di disciplina (100 ppm) copre questo
comportamento.

## Istante virtuale di decisione

L'istante di decisione D vive sul timeline monotonic della cattura. Il relativo wall è
D + (wall − monotonic_before) dell'ultima osservazione reale di clock disponibile a D. Così si conserva la
relazione wall/monotonic che il sampler reale avrebbe letto, senza ancorarla artificialmente.

Il replay assume calcolo istantaneo alla decisione e osservazione del feedback alla scadenza del budget dichiarato
(120 ms). Non è una misura di CPU.

Tutto il resto del protocollo resta invariato.
