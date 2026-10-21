# Integrazione, promozione e rollback

## Dipendenze verificate, nessun merge eseguito

| Passo | Riferimento GitHub verificato | SHA |
|---|---|---|
| Baseline master | master |07b461f5dd01c0ad3ec2fce58cf5fb81f32320fb|
| Dipendenza Paper | review/hyperliquid-autonomous-paper-v1 |b5f2047e38ef76cd953a2ddb308b0b6b92b82dcf|
| Migrazione V2 | review/hyperliquid-pair-selection-v2-v1 |c017d1d0ebecaf16bd2afe3231272a694c76e3df|
| Qualificazione | qualification/hyperliquid-v2-final-v1 |3de75de sorgenti + commit di evidenze|

I merge-base dei primi due passaggi coincidono esattamente con il predecessore.
Il `merge-tree --write-tree` read-only produce l'albero del discendente in entrambi
i casi: nessun conflitto a questi SHA e promozione fast-forward possibile. Non
sono stati modificati branch master o il checkout operativo. Grafo e differenze
complete in STRUCTURE_EVIDENCE.json; remote refs ricontrollate prima del push.

Differenze master→Paper:75file,46323aggiunte/11rimozioni incluse molte evidenze;
Paper→V2:67file,40871aggiunte/29rimozioni incluse evidenze. Non interpretare
il volume documentale come altrettanto codice operativo. Questa qualificazione adatta runner Research, discovery e wiring HL verso Paper,
aggiunge diagnostica e11test, poi docs/receipt. Nessun cambiamento al percorso MEXC.

## Ordine di promozione proposto

1. Review e approvazione esplicita della dipendenza Paper b5f2047, inclusi i
   fix accounting/admission/lease e il perimetro pubblico/locale. Confrontare
   i suoi test con master usando le identità archiviate; ricontrollare remote
   refs prima di promuovere. Nessuna fusione implicita di vecchi audit-only branch.
2. Review della migrazione V2 c017d1d sopra quella dipendenza: tutte4512identità
   preservate, FULL4536 ripetuta qui. Confermare autorità V2 distinta, nessun
   fallback V1 e receipt di codice/profilo, non di redditività.
3. Review di questa qualificazione: Q01 fail-closed, API prepare compatibile,
   nuovi raw clock, diagnostica senza autorità; FULL finale ed evidenze. I
   dataset devono conservare la versione sorgente con cui sono stati registrati.
4. Solo dopo autorizzazione umana al merge su master: fast-forward delle
   dipendenze in ordine o PR impilate. Se si usa squash/cherry-pick o master
   avanza, non assumere più lo stesso grafo: nuova verifica degli alberi e FULL
   ufficiale con confronto identità. Non mescolare questi cambi con modifiche
   locali al pair selector nel checkout operativo.
5. Dopo integrazione, ricontrollare source/profile receipt sul tree effettivo.
   Nuova prova di lettura/replay offline, quindi un nuovo eventuale piano pubblico
   autorizzato. L'autorizzazione merge non autorizza una campagna lunga o trading.

Raccomandazione: codice proponibile per review/merge condizionale, mantenendo
modalità public research/local Paper e gate chiusi sui dati insufficienti.
**Non promuovere una qualifica statistica o production-ready**. Un ordine di merge
senza conflitti testuali non prova compatibilità economica o stabilità di rete.

## Rischi di regressione

Il nuovo stop può rifiutare acquisizioni precedentemente COMPLETE sotto carico:
è intenzionale per evitare loss. Raw aggiuntivi aumentano storage e letture RSS;
soft budget non limita il singolo parsing. CLI --coins non deve aggirare metadata
o quote USDC; test negativi e live recheck lo coprono. Profilo statistico, timing,
Risk e U1 invariati. Import MEXC/CCXT residui espongono a problemi di packaging
futuri; non si propone una riscrittura per rimuoverli in questa fase.

## Rollback

Arrestare controller e conservare raw, prefissi, journal, lease, ordini e saldi;
non cancellare dataset o creare nuova root con capitale azzerato. Quarantena e
decisioni su inventory restano native. Nessuna liquidazione/rotazione automatica.

Nuovi commit di revert su branch review, nessun reset o force-push master. Il
rollback del runner non deve riabilitare perdita silenziosa: se si torna a un
tree vulnerabile Q01, acquisizioni non promuovibili finché corretto. Una receipt
di altro source/profile non è riutilizzabile; ripetere FULL e qualifica sul tree
di rollback. Non attivare V1 come fallback. Conservare sempre il checkout/sorgenti
con cui ricostruire gli studi storici. Le modifiche locali originali restano intatte.
