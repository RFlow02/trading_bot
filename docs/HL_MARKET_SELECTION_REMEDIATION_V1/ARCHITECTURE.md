# Architettura e confini

```mermaid
flowchart TD
  A[Metadata e identità Spot USDC] --> B[Universo congelato nel piano]
  B --> C[Raw sigillati e replay verificato]
  C --> D[Sette gate nativi]
  D --> E[Research V2: disegno e statistica]
  E --> F[Scenario economico U1]
  F --> G[Receipt offline corrente]
  G --> H[Registry e Portfolio]
  H --> I[U1 e Risk]
  I --> J[OMS e Paper locale]
  C --> K[Diagnostica completa senza autorità]
  C --> L[Shadow temporale post hoc senza autorità]
```

La discovery alternativa usa soltanto metadata conservati e una regola dichiarata. Non genera piani VALIDATION né autorizzazioni e non viene chiamata dal selettore operativo.

`_replay_window` condivide esclusivamente le verifiche del capture. `build_window` passa sempre il manifest corrente. Lo shadow richiede esplicitamente il manifest originale del capture, verifica header, raw, wire, clock, checkpoint e seal, registra separatamente i sorgenti di analisi e non entra in `select_verified`, Registry o Paper. Un capture storico resta storico.

Gli output temporali non sostituiscono canali o metriche native. La modalità integrata con `temporal_config` continua a impedire promozione. Il nuovo percorso separato permette di studiare i medesimi raw mantenendo invariato il piano nativo e il suo ranking.

Preservati: semantica full-precision, intervalli minimi di profondità, tolleranze 250 ms, freshness Research 8 s e Paper/Risk 5 s, maker-only, ten bands U1, limiti min-notional/precision, allocazione disgiunta, Journal, Recovery, accounting e veto post-allocazione. Nessun fallback V1.
