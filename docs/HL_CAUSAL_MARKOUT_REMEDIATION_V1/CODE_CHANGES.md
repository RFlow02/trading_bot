# Modifiche implementate

- research_evidence.replay_symbol: nel solo percorso integer-ns HL, indice completo source/mid, deduplica source, budget e rifiuti rollback/conflitto. Formule, orizzonti, soglie e percorso legacy invariati.
- hyperliquid_v2_channels / hyperliquid_observation_profile: ordinali di frame/evento mantenuti nella normalizzazione e nella proiezione; nessuna modifica al payload raw o ai checkpoint storici.
- hyperliquid_v2_evidence: estratta la matematica pura _window_outputs. build_window conserva la verifica del manifest corrente prima di invocarla.
- hyperliquid_causal_markouts: nuovo schema STARK_HL_CAUSAL_MARKOUT_DIAGNOSTIC_V1 con motivi esclusivi, ostacoli entry/future separati, entry/future witness, età, lag, cadenza e disponibilità condizionata. Digest e identità esplicite.
- hyperliquid_causal_analysis: nuovo schema STARK_HL_PRESERVED_CAUSAL_ANALYSIS_V1; manifest storico e manifest di analisi separati, confronto col join indipendente, statistiche native in un contenitore senza autorità.
- run_hyperliquid_causal_markouts: CLI offline con hash del piano, manifest storico esplicito, limiti di input e creazione esclusiva dell'output.
- Nuovi test deterministici e fixture autentica derivata immutabile di @107: 717 eventi quote/trade, con SHA del database originale e digest degli eventi.

Non sono state modificate U1, formule di P&L, soglie di economia/statistica, Risk, Registry o Paper. I tre receipt distribuiti sono rigenerati dal protocollo, non correggendo manualmente hash.
