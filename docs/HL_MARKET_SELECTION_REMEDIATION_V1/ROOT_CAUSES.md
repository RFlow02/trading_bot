# Cause, correzioni e vincoli

| Categoria | Evidenza | Intervento/esito |
|---|---|---|
| Difetto confermato | Metadata con una coppia `null`: `AttributeError`, universo interrotto | Controllo del singolo record e mantenimento dell'esclusione; nessuna identità ricostruita dal ticker |
| Difetto confermato | Receipt con hash corrente ma senza prove, anche con claim live, accettata come `QUALIFICATION_TRIAL` | Schema V2 pubblico, integrità receipt/profilo/config, bundle FULL verificato, fonte, scope, policy, tempo e vincolo a selezione V2; ricevute incomplete rifiutate |
| Lacuna diagnostica | `select_verified` riassumeva esclusioni diverse come `V2_NOT_RESEARCH_CANDIDATE` | Conservato il motivo generale e aggiunti tutti i motivi statistici/design/gate per ogni finestra; ranking e soglie non cambiati |
| Difetto confermato | Il diagnostico storico rifiutava l'envelope `fast:true` già supportato dal parser nativo | Riutilizzato `snapshot_core` con modalità dichiarata dal piano e stessi controlli; nessun allargamento del parser |
| Artifact obsoleto | Master manifest `b29f30ad…`, receipt V2 `a7b37528…`; precedente V1 `49ca064f…` | Rifiuto preservato; nuova generazione offline dei soli tre profili V2 dopo FULL finale |
| Restrizione intenzionale | `temporal_config` cambia estimando e non eredita qualifica | Veto preservato; nuovo percorso post-hoc shadow senza autorità |
| Limite di campionamento | Top-volume piccolo è una priorità di budget, non prova di opportunità | Diagnostico research con strati di notional preregistrabili; selettore operativo invariato |
| Limite empirico/statistico | Spread troppo stretto, celle con missingness >20%, meno di 20 blocchi | Esclusione preservata; non risolvibile correggendo hash o abbassando soglie |
| Assunzione non verificata | Indipendenza/rappresentatività, missingness non informativa, asset non classificati | Nessuna approvazione ricavata automaticamente da stringhe o nomi |

Le receipt sono prove locali di release, non attestazioni crittografiche contro chi può riscrivere codice e intero bundle fidato. Hash copiati, campi incoerenti, mancanze e alterazioni sono rifiutati; il trust root resta l'operatore/release locale.

La prima esecuzione con Python di sistema aveva SQLite 3.50.4, rifiutato dal Journal. È stato usato il runtime preesistente Python 3.14.7 / SQLite 3.54.0 senza cambiare il guard del Journal. Baseline e FULL finali usano lo stesso runtime.
