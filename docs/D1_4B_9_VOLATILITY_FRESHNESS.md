# STARK — D1.4B-9: freschezza della volatilità coerente con il suo produttore

Baseline `b586c73ccf268959c6071e2acb55b4389bea22b3`. Opzione (a) approvata dall'utente dopo il Trial 2 (`stark_evidence/trial2/TRIAL2_REPORT.md`). È una modifica di **solo piano**: nessun codice produttivo o contratto frozen cambia.

## Problema

- **Produttore:** la volatilità è ricampionata ogni 1,0 s (`market_data/market_files/mexc_client.py:14`, `VOLATILITY_SAMPLE_INTERVAL_SECONDS = 1.0`), quindi la sua età a una decisione D varia tra 0 e ~1 s.
- **Regola:** nel piano `stale_volatility.veto_after_ms` era 100.
- **Effetto nel Trial 2:** VETO_NEW_ORDERS per `STALE_VOLATILITY` in 19 cicli su 24, 2 ALLOW su 23 cicli di apertura, un solo PLACE.

Il veto era fail-closed e corretto rispetto alla regola dichiarata. Era però incoerente col produttore, e quindi rendeva il trial economicamente vuoto.

## Evidenza

Età della volatilità a D, ricostruita da 18.899 decisioni in tre Shadow pubbliche (D1.4B-5, D1.4B-6, campagna pre-Paper):

| Statistica | Valore |
| --- | --- |
| p50 | ~500 ms |
| p99 | ~1.000 ms |
| p99,9 | ≤ 1.014 ms |
| massimo | **1.025 ms** |
| quota oltre 100 ms | ~90 % (coerente col Trial 2) |
| quota oltre 1.500 ms | **0** |

## Modifica

Nel piano (`docs/D1_4B_7_TRIAL_PLAN_CANDIDATE.json`), `risk_config.stale_volatility.veto_after_ms` passa da 100 a **1.500**: un intervallo di campionamento più ~475 ms di margine sul massimo osservato. Tutto il resto è invariato:

- ticker e depth restano a 100 ms;
- `fail_action`, `unavailable_policy`, deadline, timing, readiness, capitale e budget invariati.

Un produttore di volatilità fermo oltre 1,5 s resta bloccato da Risk.

Nuovo SHA-256 canonico del piano: `8dac4b0848c4a068c33e2758224dc5231e243061c198426d710abf9989cc040d`. Il consenso del Trial 2 è legato a `254eb6eb…` e verrebbe rifiutato.

## Verifica

- Due nuovi test:
  - coerenza tra la soglia del piano e l'intervallo del produttore (ticker e depth invariati);
  - Risk nativo con la configurazione del piano, che ammette età 0, 1.025 e 1.500 ms e mette il veto a 1.501 e 1.600 ms.
- Con il vecchio valore entrambi i test falliscono (mutazione verificata).
- Suite completa sul runtime dedicato: 3.390 test; gli unici fallimenti sono gli 8 storici di Research, identici anche nei traceback.
- Shadow pubblica execution-disabled col nuovo piano:
  - readiness immediata, conversione 112 ms, preflight superato (età 609 ms, ritardo posseduto 149 ms);
  - closure CONSISTENT, halt CLEAN, evidenza QUALIFIED.

Nelle Shadow Risk non viene valutato con Health OK: l'effetto sui veti si misura solo nel prossimo trial autorizzato.
