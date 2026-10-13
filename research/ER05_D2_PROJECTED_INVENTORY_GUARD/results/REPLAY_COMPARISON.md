# Replay comparativi realmente eseguiti

Stessi input e parametri ER05-C. I valori economici comprendono tutti i fill nativi, inclusi quelli non certificabili maker.

## Maker fee 0.001

| Misura | Originale senza guardia | Guardia attiva |
|---|---|---|
| Equity finale | 992.8222394436 | 993.1044887438 |
| P&L totale al mid | -7.1777605564 | -6.8955112562 |
| Realizzato | -6.84616372759075542622840423606 | -6.40697614031801268757448072620 |
| Non realizzato | -0.3315968288092445737715951806 | -0.4885351158819873124255188492 |
| Fee | 6.8240992064 | 6.4994015562 |
| Drawdown | 7.2000190564 | 6.9271386562 |
| Cash finale | 695.1470181936 | 570.1337902438 |
| Base finale | 0.11715 | 0.16646 |
| Costo medio | 2543.805532042759236651912891 | 2543.909849909179306214258794 |
| Massima esposizione attuale a mid | 997.79546330 | 898.10234140 |
| Fill BUY/SELL | {'ASK': 46, 'BID': 47} | {'ASK': 46, 'BID': 45} |
| Quantità BUY/SELL | {'ASK': '1.28387', 'BID': '1.40102'} | {'ASK': '1.19534', 'BID': '1.36180'} |
| Notional BUY/SELL | {'ASK': '3263.0351619', 'BID': '3561.0640445'} | {'ASK': '3038.0173740', 'BID': '3461.3841822'} |
| Cicli BUY→SELL→BUY | 10 | 10 |
| Risk | {'ALLOW': 333, 'DEGRADE': 5, 'HARD_STOP': 10} | {'ALLOW': 338, 'HARD_STOP': 10} |
| KEEP/PLACE/REPLACE/CANCEL | {'CANCEL': 16, 'KEEP': 1032, 'PLACE': 223, 'REPLACE': 713} | {'CANCEL': 14, 'KEEP': 957, 'PLACE': 230, 'REPLACE': 715} |
| Comandi | {'CANCEL_ASK': 100, 'CANCEL_BID': 105, 'PLACE_ASK': 104, 'PLACE_BID': 108} | {'CANCEL_ASK': 93, 'CANCEL_BID': 109, 'PLACE_ASK': 96, 'PLACE_BID': 112} |
| Riserva quote media | 256.4678 | 251.1256 |
| Esito ordini | {'CANCELLED_PARTIAL': 1, 'CANCELLED_UNFILLED': 140, 'FILLED': 71} | {'CANCELLED_PARTIAL': 1, 'CANCELLED_UNFILLED': 137, 'FILLED': 70} |
| Crossed arrival | 6 | 6 |
| Fill su crossed | 9 | 9 |
| Unknown queue opportunities | 9 | 9 |
| Massimo R0 | 0.9999742443286866 | 0.8999854862265554 |
| Massimo R1 | 0.9999742443286866 | 0.8999987887541264 |
| Massimo R2 | 0.9999742443286866 | 0.8999987887541264 |
| Massimo N2 | 997.7954633 | 898.1023414 |
| Massimo ordini attivi | 6 | 6 |
| Massimo cancel-pending | 6 | 6 |
| BID accept/trim/drop | {'ACCEPT': 108} | {'ACCEPT': 100, 'DROP': 20, 'TRIM': 12} |
| Quantità proposta/ammessa/rimossa | {'accepted': '209857/50000', 'proposed': '209857/50000', 'removed': '0'} | {'accepted': '21431/5000', 'proposed': '94107/20000', 'removed': '8383/20000'} |
| Batch prevenibili oltre limite | [69, 79] | [] |
| Cicli residenti oltre limite | [70, 71, 72, 73, 74, 75, 76, 77, 78, 80, 81, 82, 83] | [] |

Prima divergenza comandi 69, fill/Accounting 73, Risk 74. Cicli di intervento reali: [69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 241, 243, 247, 249, 253, 255, 259, 261, 265, 271].

ACCEPT/TRIM/DROP contano solo le azioni PLACE BID del diff, non i livelli desired KEEP. DROP comprende anche il funding gate originario; le ragioni del guard sono conservate separatamente. Quantità razionali sono esatte, senza un ledger alternativo.

## Maker fee 0

| Misura | Originale senza guardia | Guardia attiva |
|---|---|---|
| Equity finale | 999.64582205 | 999.60416430 |
| P&L totale al mid | -0.35417795 | -0.39583570 |
| Realizzato | -0.31979822854114733298960679566 | -0.33033678153649728166829878752 |
| Non realizzato | -0.03437972145885266701039377441 | -0.06549891846350271833170168090 |
| Fee | 0E-7 | 0E-7 |
| Drawdown | 0.40474580 | 0.45521815 |
| Cash finale | 699.8361818 | 576.6334658 |
| Base finale | 0.11799 | 0.16646 |
| Costo medio | 2541.266378264758476709978759 | 2541.368481427751428080810415 |
| Massima esposizione attuale a mid | 999.93065510 | 899.93250580 |
| Fill BUY/SELL | {'ASK': 46, 'BID': 47} | {'ASK': 46, 'BID': 45} |
| Quantità BUY/SELL | {'ASK': '1.28387', 'BID': '1.40186'} | {'ASK': '1.19606', 'BID': '1.36252'} |
| Notional BUY/SELL | {'ASK': '3263.0351619', 'BID': '3563.1989801'} | {'ASK': '3039.8476068', 'BID': '3463.2141410'} |
| Cicli BUY→SELL→BUY | 10 | 10 |
| Risk | {'ALLOW': 333, 'DEGRADE': 5, 'HARD_STOP': 10} | {'ALLOW': 338, 'HARD_STOP': 10} |
| KEEP/PLACE/REPLACE/CANCEL | {'CANCEL': 16, 'KEEP': 1031, 'PLACE': 222, 'REPLACE': 715} | {'CANCEL': 14, 'KEEP': 977, 'PLACE': 227, 'REPLACE': 698} |
| Comandi | {'CANCEL_ASK': 100, 'CANCEL_BID': 105, 'PLACE_ASK': 104, 'PLACE_BID': 108} | {'CANCEL_ASK': 93, 'CANCEL_BID': 106, 'PLACE_ASK': 96, 'PLACE_BID': 109} |
| Riserva quote media | 256.2499 | 252.2594 |
| Esito ordini | {'CANCELLED_PARTIAL': 1, 'CANCELLED_UNFILLED': 140, 'FILLED': 71} | {'CANCELLED_PARTIAL': 1, 'CANCELLED_UNFILLED': 134, 'FILLED': 70} |
| Crossed arrival | 6 | 6 |
| Fill su crossed | 9 | 9 |
| Unknown queue opportunities | 9 | 9 |
| Massimo R0 | 0.9999845092657466 | 0.8999929540067545 |
| Massimo R1 | 0.9999845092657466 | 0.8999991999922747 |
| Massimo R2 | 0.9999845092657466 | 0.8999991999922747 |
| Massimo N2 | 999.9306551 | 899.9325058 |
| Massimo ordini attivi | 6 | 6 |
| Massimo cancel-pending | 6 | 6 |
| BID accept/trim/drop | {'ACCEPT': 108} | {'ACCEPT': 101, 'DROP': 20, 'TRIM': 8} |
| Quantità proposta/ammessa/rimossa | {'accepted': '419819/100000', 'proposed': '419819/100000', 'removed': '0'} | {'accepted': '418261/100000', 'proposed': '229493/50000', 'removed': '1629/4000'} |
| Batch prevenibili oltre limite | [69, 79] | [] |
| Cicli residenti oltre limite | [70, 71, 72, 73, 74, 75, 76, 77, 78, 80, 81, 82, 83] | [] |

Prima divergenza comandi 69, fill/Accounting 73, Risk 74. Cicli di intervento reali: [69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 241, 247, 253, 259, 265, 271].

ACCEPT/TRIM/DROP contano solo le azioni PLACE BID del diff, non i livelli desired KEEP. DROP comprende anche il funding gate originario; le ragioni del guard sono conservate separatamente. Quantità razionali sono esatte, senza un ledger alternativo.
