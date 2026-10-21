# Verifica della release

Manifest finale `8d381a5b4fd633f8d4cdd7d217837b694d3bf44c103ca497fa463e382af3c8e9`, commit dei sorgenti `f60a24651a579145be96b80c8e774ea66cf2dc99`. FULL 4745 terminata PASS prima della generazione. Il protocollo `tools.run_hyperliquid_qualification` verifica sorgenti, tutti i byte del tree testato, completamento dei moduli, identità/esiti e profili già testati. Baseline di confronto: precedente review_followup_final da 4725 test.

Tre receipt V2 (exact, SLOW, FAST) emesse dal protocollo, con unico bundle nuovo QUALIFICATION_EVIDENCE.zip. Verifica reale della distribuzione: 3 PASS, 45 mutazioni di un campo CampaignConfig per volta REFUSED, 3 receipt precedenti REFUSED e 3 receipt precedenti con source relabel/hash ricalcolato REFUSED. I 15 parametri operativi restano tutti vincolati. Nessuna modifica manuale dei source pin o dei profili.

Dopo FULL, gli unici file già esistenti modificati sono i tre artefatti receipt generati; i nuovi documenti sono aggiunti dopo la qualificazione. I sorgenti runtime e i test sono congelati. Il manifest degli artefatti normalizza LF soltanto per testo; ZIP hashati come byte originali. Vecchie ricevute conservate nell'archivio della baseline.

Gli originali sono invariati: 1934 file del checkout personale e entrambe le acquisizioni/copie. Le capture originali rimangono associate al manifest 08fbe7d3bb08156ba5bd703724359fd143abc0dabea1caaffd9a2765d51947a8; il percorso nativo corrente le rifiuta. Il contenitore di ricostruzione storica espone entrambi i manifest e nessuna autorità. Un report causale presentato come profilo al resolver Paper viene rifiutato prima di costruire Registry.

Evidenza machine-readable: evidence/RELEASE_VERIFICATION.json. Stato: branch e commit solo locali, nessun push/merge.
