# Hyperliquid Market Selection — Remediation V1

Aggiornamento successivo alla review: [configurazione completa, preflight e nuova qualificazione](REVIEW_FOLLOWUP/REPORT.md). I conteggi e le dichiarazioni seguenti descrivono la prima release; il follow-up contiene le prove correnti.

Data: 21 ottobre 2026. Base remota verificata: `master` / `6b26b7891f3b85ea4e88aa79686d39a77ff653b7`. Branch locale: `fix/hl-market-selection-remediation-v1`.

## Verdetto

Corretti i difetti riprodotti di discovery, ricevute incomplete e diagnostica FAST; completata la propagazione delle esclusioni. Implementati diagnostico diversificato e shadow temporale separato. Nessun mercato viene promosso per riempire la shortlist.

FULL finale: **4709 test, 4706 PASS, 3 SKIP**, zero errori di identità/fixture, 26 nuove identità. Tutte le 4683 identità della baseline conservano l'esito. I sorgenti non sono cambiati durante la suite. Vedi [prove](TEST_EVIDENCE.md).

## Le dieci risposte

1. **Discovery:** sì; metadata Spot/USDC uniti per identità esatta. Una riga malformata non interrompe più tutto l'universo. Il campionamento diversificato è opt-in e solo research.
2. **Osservazione:** sì per i contratti supportati, con indisponibilità esplicite. Ricostruiti esattamente i due dataset pubblici storici con i propri sorgenti. Nessuna interpolazione, heartbeat inventata, rinnovo da duplicati o aumento dei 250 ms.
3. **Candidati sintetici:** sì; fixture valide attraversano sette gate, Research V2, economia, Registry, Portfolio, Risk, OMS e Paper con replay esatto e accounting riconciliato.
4. **Shortlist reali vuote:** disegno/durata insufficienti, spread e persistenza sotto soglia, missingness e blocchi statistici insufficienti per lato/orizzonte. Profondità e coverage passano già nei campioni analizzati. La classificazione degli asset resta un requisito separato.
5. **Blocchi corretti:** crash metadata individuale, accettazione di ricevute pubbliche incomplete ricostruite copiando hash, incompatibilità del diagnostico FAST, perdita dei motivi specifici nel riepilogo. Le ricevute V2 correnti sono rigenerate dopo FULL con prove legate ai sorgenti congelati.
6. **Blocchi intenzionali:** rifiuto receipt obsolete; assenza di fallback V1; separazione temporale; classificazione verificata; disegno preregistrato, statistica, economia, capitale e veto Risk.
7. **Receipt finali:** i tre profili V2 configurati (exact, SLOW e FAST) hanno nuove receipt di sola qualificazione software offline. Le copie precedenti sono preservate; la vecchia receipt V1 multipolicy resta storica e rifiutata. Verifica automatica in `evidence/FINAL_RECEIPT_VERIFICATION.json`.
8. **Mercati reali completamente qualificati:** non dimostrati nell'universo osservato. Le due ricostruzioni pubbliche producono ranking vuoto; le prove sintetiche non sono prove di opportunità reali.
9. **Prima del Paper pubblico:** nuovo piano VALIDATION preregistrato, classificazioni e assunzioni motivate, almeno tre finestre in almeno due regimi UTC, tutti i gate e i quattro gruppi statistici soddisfatti, scenario U1 finanziabile dopo allocazione, receipt corrente e autorizzazione specifica al trial.
10. **Autorizzazioni umane:** acquisizione pubblica con budget/calendario espliciti, eventuale Paper pubblico, push/merge e qualsiasi attività su account reale. Nessuna di queste azioni è stata avviata qui.

Nessun wallet, endpoint privato, firma o ordine reale. Nessun push o merge. Checkout originale e materiale storico preservati. La release non dimostra redditività o disponibilità continua di liquidità.

[Cause e correzioni](ROOT_CAUSES.md) · [Funnel](FUNNEL_DIAGNOSTICS.md) · [Architettura](ARCHITECTURE.md) · [Modifiche](CHANGE_SUMMARY.md) · [Limiti](REMAINING_LIMITATIONS.md) · [Prossimo esperimento](NEXT_EXPERIMENT.md).
