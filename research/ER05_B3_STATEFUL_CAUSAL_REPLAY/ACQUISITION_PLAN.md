# ER05-B3 — Piano dati motivato, nessuna acquisizione eseguita

## Primo passo: usare meglio ciò che esiste

Prima di acquisire altro, qualificare offline il candidato native ETH D1.4B-6/public_shadow, come studio tecnico separato con protocollo fissato prima dei suoi outcome. Riutilizzare il reducer/decoder/captured_events nativi e i seed REST originali; verificare il punto di applicazione del seed e i prefissi, selezionare una sola finestra per regola temporale esplicita (mai P&L), attestare coverage dei prezzi resting e near-touch, quantità/grid, depth/top contradiction, late events e maker al vero arrivo del modello. Usare availability originale e Q0 originale entro expiry, senza installare il renewal candidate storico. Ricostruire gli owner una volta e confrontare intera trace cross-process; non adottare automaticamente il vecchio journal a un BID.

Questo potrebbe qualificare un **replay descrittivo condizionale del prefix ricevuto** di~5 minuti, senza evidenza di profitto reale o significatività statistica. Non affermiamo che i native siano inutilizzabili o che occorra sempre nuovo live data. Se fallisce, conservare la causa/trace e non cambiare mercato/parametri per salvare il risultato. Lo smoke eventualmente successivo deve dichiarare ogni limite; non sostituisce il gate economico richiesto in questa consegna.

## Dati necessari per il mercato primario e per una replica economica

Per ENA/USDT conservare insieme: wire/receipt identity e trade_id se la fonte li fornisce, from/to versions e seed REST completo con bracket e punto di applicazione, producer decode/apply/availability originali, lineage/transport faults, clock sample/anchor/expiry/closure e assunzioni P/drift/skew, snapshot/top/depth as-of e band edges, metadata venue originali alla data e last-trade disponibile, fonte fee esplicita. Riusare recorder/driver/supervisor e protocolli esistenti; nessun nuovo book reducer o ledger. L'adapter native corrente è ETH-only: generalizzarlo a ENA richiede scope e review di una modifica futura, non una falsa conversione di snapshot legacy in CausalFrame. Non è autorizzata da questo dossier.

Se la fonte pubblica continua a non permettere verifica indipendente di identità/completeness, documentare il limite. Acquisire più bytes senza semantica migliore non lo corregge. Nessuna acquisizione con credenziali/private execution o ordine reale è proposta in questa fase. Calibrazione FIFO/queue e fill reali resterebbe una fase separata con propri prerequisiti.

Coverage: congelare la geometria/cadence del protocollo e determinare il massimo insieme raggiunto da desired e ordini persistenti, comprese latenza/cancel; registrare i livelli fino a quel perimetro con margine dichiarato e cap fail-stop. La banda100 bps passa il desired audit presente; non promette sufficienza universale dopo drift. Missing/out-of-band => UNKNOWN/stop secondo protocollo, mai zero artificiale.

## Dimensione e indipendenza del campione

Proposta incrementale, non promessa di potenza: prima una sessione diagnostica bounded che copra startup+warmup+decisioni+drain, poi finestre complete di30–60 minuti su più giorni e condizioni predefinite, tutte conservate incluse zero-fill/fail-stop. Un solo mercato/sessione per replay; nessuna concatenazione di wallet o reset dei saldi tra decisioni. Rinnovi clock lunghi non vengono inventati: sessioni entro qualification originale o chiusura e nuova sessione esplicita.

Per inferenza economica preregistrare unità=sessione, blocchi temporali/dipendenza, costi/residual mark/exit, split temporale train/validation/OOS e criteri di precisione/potenza prima dei risultati. Soglie di sufficienza vanno giustificate da varianza/dependence osservate nel pilot e poi congelate per l'OOS: nessun numero di finestre scelto finché appare profitto. Pilot non è OOS, migliaia di quote nello stesso mercato non sono migliaia di campioni indipendenti. Pair Selector e geometria restano invariati.

## Gate di acquisizione e sequenza

1. Qualifica offline degli asset native esistenti; nessun live necessario per questa verifica.
2. Specifica dei soli campi realmente mancanti e compatibilità per simbolo nelle responsabilità esistenti.
3. Piano/preregistrazione e autorizzazione separata per eventuali nuove catture pubbliche bounded.
4. Integrità/completeness/coverage/clock prima di harness; poi native stateful correctness e contabilità.
5. Solo dopo, metriche descrittive con residui e costi; inferenza OOS distinta, senza tuning per P&L.

Nessun comando live è incluso nella riproduzione e nessuna cattura viene avviata dal piano.
