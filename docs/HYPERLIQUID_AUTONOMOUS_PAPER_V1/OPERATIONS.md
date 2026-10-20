# Esecuzione locale Paper

Baseline: master `07b461f5dd01c0ad3ec2fce58cf5fb81f32320fb`. Python 3.14.7,
SQLite 3.54.0, CCXT 4.5.78. Il trasporto pubblico usa aiohttp/REST esistenti;
non richiede SDK, coincurve, account o credenziali. Il runner non espone gateway
di esecuzione Hyperliquid. I moduli di firma di CCXT non vengono chiamati.

Da root repository, con il runtime qualificato:

```powershell
python -B -s -m research.run_hyperliquid_paper run --config config/hyperliquid_u1_paper_pilot_v1.json --output runs/hl-pilot-unique --seconds 180 --max-candidates 6
python -B -s -m research.run_hyperliquid_paper inspect --capture runs/hl-pilot-unique/capture
python -B -s -m research.run_hyperliquid_paper replay --capture runs/hl-pilot-unique/capture --output runs/hl-replay-unique
```

Output nuovo per ogni campagna; riutilizzare il dominio è vietato. La configurazione
autorizza solo simulazione locale: la receipt deve anche corrispondere al codice.
Metadata e ranking non sono permessi operativi. Zero coppie ammesse è un esito valido.
Il prefilter ordina per volume per spendere un budget di osservazione limitato;
il ranking finale è quello quantitativo V1. V2 non abilita sessioni.

La strategia è `U1`, `H1` o `TRADITIONAL`; il replay controfattuale supporta
`--policy H1` e `--queue-multiplier 2`. Un cambiamento di modello non è replay
esatto e il risultato lo dichiara. Il modello FIFO pubblico non identifica la
vera posizione in coda. I risultati sintetici non dimostrano rendimento.

## Arresto e limiti

Il trasporto è limitato a sette giorni; la campagna può terminare prima per budget
di righe, byte, reorder, trade ID, disconnessione o errore. Non sostituisce dati
mancanti con zero. Una disconnessione durante Paper mette in quarantena la
campagna; riconnettersi non ricostruisce i trade perduti. Gli ordini e il capitale
residui rimangono registrati e vincolati: nessuna liquidazione automatica.

Un journal esistente non viene riaperto con saldi iniziali. Usare inspect/replay
in un dominio nuovo; la ripresa operativa dopo crash rimane OPEN. Un capture
non COMPLETE è analizzabile solo con `--allow-incomplete`, senza attestare
assenza di perdita. Nessuna campagna multi-day è già qualificata: occorrono
misura disco/cadence, durata dei budget e prove di fault sul carico scelto.

## Evidenza smoke M8

Campagna pubblica di 130 secondi, 6 candidate automatiche, 336 coppie metadata;
2.248 frame, capture COMPLETE, 2.250 record e 2.376.426 byte payload.
Nessuna coppia ammessa; nessun ordine venue. Receipt ancora NOT_QUALIFIED durante
lo smoke. I profili hanno evidenza depth insufficiente: i gate restano chiusi.
Il file di evidenza M9 riporta esclusioni, cadenza e hash del dataset conservato.
Lo smoke verifica feed/discovery/recording/arresto, non un Paper pubblico con fill.
