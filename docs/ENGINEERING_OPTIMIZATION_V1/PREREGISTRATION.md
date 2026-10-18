# Pre-registrazione — confronto delle policy di discovery

Questo protocollo è fissato **prima** di qualsiasi nuova campagna. Serve a stabilire se una policy di discovery
seleziona un campione più *informativo*, non solo più diversificato, senza adattare le policy ai risultati.
Non misura profitto, edge o idoneità al rilascio.

## Metrica primaria

`complete_profiles_per_slot_hour` (calcolata da `research.discovery_comparison.acquisition_efficiency`):

- un profilo è **completo** quando il Pair Selector ha valutato ogni gate (nessun gate `UNAVAILABLE`, nessuna
  feature di ranking mancante), qualunque sia l'esito PASS/FAIL: è informazione sul mercato, non un giudizio;
- le **slot-ore** sono la capacità di osservazione impegnata: membri × durata richiesta per ogni finestra, più
  membri × durata della sonda per `PROBED_DISCOVERY_V1`.

Metriche secondarie, riportate sempre insieme alla primaria: `evaluable_gate_fraction`, numero di profili
completi, warm-up falliti, copertura media dei profili, celle spread×volume coperte, costo in chiamate REST.

## Protocollo

1. Policy confrontate: `LEGACY_SPREAD_V1`, `BALANCED_DISCOVERY_V1`, `PROBED_DISCOVERY_V1` con i parametri
   predefiniti presenti nel commit qualificato. **Nessuna modifica di parametri tra una campagna e l'altra.**
2. Stessi filtri dichiarati (budget, spread, volume), stesso file Selector, stessa durata e intervallo.
3. Almeno **6 campagne** per policy, distribuite su giorni feriali e fine settimana e su almeno tre fasce
   orarie UTC; le policy si alternano nello stesso giorno per ridurre l'effetto del regime di mercato.
4. Ogni campagna conserva il report completo; il confronto offline usa `research.discovery_comparison` e
   registra lo SHA-256 di ogni input.
5. Decisione: una policy è dichiarata "più informativa" solo se la mediana della metrica primaria è migliore
   in almeno 5 coppie su 6 dello stesso giorno/fascia, e le metriche secondarie non mostrano un costo nascosto
   (più chiamate REST per profilo completo, meno celle coperte). Altrimenti l'esito è "non dimostrato".
6. Un risultato positivo non autorizza alcun cambio di default, soglia o contratto di rilascio: resta una
   proposta da approvare.

## Esclusioni dichiarate

- Nessuna selezione a posteriori di campagne; una campagna fallita per errore tecnico resta nel registro con il
  suo motivo e non viene sostituita.
- Nessuna lista di simboli preferiti (IOTX, ZK o altri) entra nelle policy.
- Le soglie del Pair Selector non cambiano per rendere "completo" un profilo.
