# Modifiche e motivazioni

| Sorgente/funzione | Modifica |
|---|---|
| `orchestration/hyperliquid_policy.py:97` (`resolve_paper_trial`) | Rifiuto robusto tipi invalidi e controllo completo delle receipt pubbliche; nessuna nuova autorità live. |
| `orchestration/hyperliquid_qualification.py:57` (`verify_public_receipt`) | Verifica fail-closed di integrità, tempo, scope, source, profilo, config e prove FULL locali. |
| `tools/run_hyperliquid_qualification.py:16` (`qualify`) | Rigenerazione riproducibile dopo freeze/FULL e confronto delle identità precedenti; nessun hash sostituito a mano. |
| `pair_selection/selector_files/hyperliquid_discovery.py:51` (`discover`) | Esclusione di record individuali malformati; altre identità e default invariati. |
| `pair_selection/selector_files/hyperliquid_v2_selection.py:66` (`select_verified`) | Propagazione completa dei motivi senza cambiare ammissione/ordinamento. |
| `research/research_files/hyperliquid_v2_evidence.py:51` (`_replay_window`) | Riutilizzo delle verifiche causalmente identiche; ingresso operativo sempre vincolato ai sorgenti correnti. |
| `research/research_files/hyperliquid_funnel.py:52` (`funnel_report`) | Sette gate per tutte le finestre e dimensioni separate; nessuna autorità. |
| `research/research_files/hyperliquid_funnel.py:125` (`diagnostic_universe`) | Diversificazione di sola ricerca mediante strati deterministici di notional. |
| `research/research_files/hyperliquid_temporal_shadow.py:19` (`analyze_preserved`) | Shadow post hoc su raw autentici con provenance doppia e budget risorse. |
| `research/run_hyperliquid_v2_diagnostics.py:23` (`depth_observation`) | Supporto diagnostico FAST con envelope e parser già qualificati. |
| `research/run_hyperliquid_funnel.py:10` (`main`) | CLI offline esplicita per diagnostica e metadata. |
| `research/run_hyperliquid_temporal_shadow.py:12` (`main`) | CLI offline distinta dallo studio preregistrato. |

Hash LF e tutte le posizioni sono in `evidence/SOURCE_LOCATIONS.json`; il manifest runtime completo è in `evidence/SOURCE_MANIFEST.json`. Prove di regressione nel nuovo `research/research_tests/test_hyperliquid_remediation.py`; i test esistenti non sono modificati.
