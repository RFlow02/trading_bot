"""Export native public results of the deterministic scenarios; no live data."""
import argparse
import hashlib
import json
from pathlib import Path
from .scenario import cancel_race, encode, multiple_levels, recycled

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--output-dir',type=Path,required=True)
    args=parser.parse_args();args.output_dir.mkdir(parents=True,exist_ok=True)
    scenarios={'T02':recycled(),'T03_zero_ahead':multiple_levels(0.),'T03_ahead_02':multiple_levels(.2),'T06_T08':cancel_race()}
    payload={name:dict(events=rt['events'],steps=rt['trace'],final_audit=encode(rt['audit'].entries()),unmodeled=encode(rt['paper'].unmodeled_fill_opportunities())) for name,rt in scenarios.items()}
    path=args.output_dir/'NATIVE_TRACES.json'
    path.write_text(json.dumps(payload,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8',newline='\n')
    lines=['# ER05-B — Traccia contabile osservata','',
           'Risultati restituiti dal closed loop pubblico. I saldi intermedi di batch con più fill non sono inventati: la riga mostra prima/dopo l’intero feedback. T02 ha un solo fill per batch e identifica ogni evento economico.', '']
    for name,rt in scenarios.items():
        lines += [f'## {name}','', '| Step / exchange finale | Fill applicati: lato quantità @ prezzo | Base prima → dopo | USDT prima → dopo | Costo medio dopo | Fee cumulative | P&L realizzato | USDT disponibile dopo |', '|---|---|---|---|---|---|---|---|']
        for row in rt['trace']:
            before=row['before']['accounting'];after=row['after']['accounting'];applied=row['result']['feedback_result']['apply_results']
            fill_text='; '.join(f"{entry['order']['side']} {entry['applied_fill']['quantity']} @ {entry['applied_fill']['price']} ({entry['applied_fill']['fill_id']})" for entry in applied if entry['applied_fill'] is not None) or '—'
            available=row['after']['capital']['pre_trade_capital_budget']['quote_quantity']
            lines.append(f"| {row['label']} / {row['after']['exchange_ms']} | {fill_text} | {before['base_quantity']} → {after['base_quantity']} | {before['quote_quantity']} → {after['quote_quantity']} | {after['average_cost']} | {after['fees_paid_quote']} | {after['realized_pnl']} | {available} |")
        lines += ['', 'Eventi, desired orders, piani, PreparedCommand, risposte, snapshot prima del feedback, riserve e audit sono in NATIVE_TRACES.json.', '']
    (args.output_dir/'ECONOMIC_TRACE.md').write_text('\n'.join(lines).rstrip()+'\n',encoding='utf-8',newline='\n')
    print(json.dumps({'scenarios':len(scenarios),'steps':sum(len(rt['trace']) for rt in scenarios.values()),'trace_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'path':str(path)}))

if __name__=='__main__':main()
