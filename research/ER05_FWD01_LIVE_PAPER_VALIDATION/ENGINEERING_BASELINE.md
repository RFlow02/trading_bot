# Baseline ingegneristica FWD-01

Base: ffec20575c9e1915df926482322315c7ea006587, branch master. Profilazione e implementazione sono state svolte in due copie isolate.
Il repository originale aveva due modifiche utente (selector e run_tests) e due cartelle untracked; non appartengono a questa patch.
Nessun commit, push o staging.

Runtime attestato: Python 3.14.7 x64, SQLite 3.54.0, Windows 11 build 26300; Ryzen 7 7800X3D, 8 core/16 thread, circa 32 GiB RAM.
Integrità completa del runtime: 4.670 file, nessun cambiamento. Hash e libreria SQLite effettivamente caricata in engineering_results.
Host condiviso con le applicazioni utente; nessun isolamento CPU, controllo termico o garanzia real-time.

Input storico: er05_e2a/run_20261014_102759, 533.055 frame raw; catalogo er05_e3b4/catalog.
Il protocollo E3B-4 ha SHA256 f84c827d79bb8ab133cede5a47fb52e20cb754eb319a9bdcb31fbd8d860c625a.
Ogni replay verifica NativeSource e i manifest storici prima di eseguire gli owner.
I 15 file di acquisizione pinned erano CRLF sul sistema Windows: il primo git archive LF ha correttamente fallito il source pin.
Sono stati verificati i contenuti normalizzati e conservati i byte originali in entrambe le copie. Nessun pin è stato allentato.

Profilo baseline ETH, 300 decisioni/81 fill, cProfile: 45,394 s wall, 44,703 s CPU, 159,4 MiB RSS.
NativeAgent.at circa 23,067 s; structure_reason circa 17,113 s; schedule 6,987 s, di cui list.sort 6,573 s.
Il costo è prevalentemente CPU: validazione completa del book, ordinamento ripetuto e scansione degli ordini storici.
RSS e conteggi documentano la crescita delle strutture; non è stata dimostrata una saturazione di memoria o un collo di bottiglia del disco.

Profilo recovery baseline v1/v2 a 100 cicli: circa 15,818 s strumentati; _history 404 chiamate/5,407 s.
Il confronto v1/v2 è contesto del codice preesistente, NON un miglioramento attribuito alla nuova patch.
Durabilità, ricostruzione e riconciliazione sono conteggiate; nessun evento o trace è soppresso.

Per comandi, output grezzi, condizioni di misura e confronti paired: REPRODUCE_IMPLEMENTATION.md e PERFORMANCE_RESULTS.md.
