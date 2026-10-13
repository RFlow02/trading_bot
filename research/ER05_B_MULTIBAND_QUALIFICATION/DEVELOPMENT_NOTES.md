# ER05-B — Correzioni delle fixture durante lo sviluppo

Le prime esecuzioni non sono evidenza di difetti produttivi. I log originali sono conservati nell'area di lavoro, esterna al package pubblicato.

- Il primo setup passava quantità a TopOfBookUpdate, il cui contratto ha solo symbol/prezzi/timestamp. Corretto il costruttore nel nuovo harness; le quantità del book restano BookLevelUpdate. Nessun DTO produttivo modificato.
- Un expected P&L iniziale .1908 era un errore aritmetico: `.1 × [101 × .999 − 99 × 1.001] = .18`. L'oracle Fraction indipendente già presente conferma .18. Corretti i tre expected delle nuove asserzioni, senza modificare fee, prezzi, quantità o percorso economico.
- PreparedCommand segue l'ordine del diff, non necessariamente il livello più vicino al touch. Il BUY originale è identificato dal prezzo 99, anziché dall'indice 0 del tuple.
- Durante cancel in-flight, i fill sugli ordini al 99/98 liberano quegli slot. Il diff frozen ordina desired/actual per lato e prezzo e riassocia il 97 pendente al desired 98; i PLACE 99/100 usano capitale realmente libero. Dopo conferma viene collocato 98. Il vecchio expected 100 imponeva un'identità di banda che il contratto pooled non richiede. La verifica di riserve, CANCEL prima del replace, assenza di doppio prezzo e nessun rilascio anticipato è rimasta intatta.

Queste correzioni riguardano esclusivamente file nuovi del package ER05-B. Nessun test esistente, formula, parametro produttivo, default o reason è stato modificato. Un reale fallimento di capitale/fill/accounting sarebbe stato lasciato rosso.

La review causale delle fixture ha inoltre aggiunto cancellazione della liquidità esterna migliore prima dei print e ripristino dopo il trade. Gli expected economici non sono cambiati; i test della versione finale sono stati rieseguiti. La sequenza evita di chiedere a un piccolo volume di attraversare size esterna ancora presente soltanto perché il matching Paper non simula tutto il book reale.

La cronologia del repricing è stata ulteriormente verificata: prima viene processato il nuovo top a 1051 e il book a 1052 in un ciclo con il vecchio snapshot noto; soltanto la decisione successiva a 1052 usa quei prezzi. Il cancel effective rimane 60 ms dalla submission, quindi si osserva a 1112. Lo startup book è datato 1000, come il primo MarketState. Un assert confronta ogni MarketState successivo con l'ultimo TOP già processato, evitando anticipazioni nella fixture. Nessun parametro di latenza o expected contabile è stato modificato.
