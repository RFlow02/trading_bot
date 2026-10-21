"""Exhaustive numeric literal index of the requested runtime perimeter.

Class labels use declared ownership rules; mathematical vs behavioural context
still requires the human architectural interpretation in the companion report.
"""
import ast,argparse,json,re,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]


def classify(path,scope,line,value):
    text=(scope+' '+line).lower()
    if 'temporal_cadence' in path:return 'F','CAUSAL_ESTIMATOR_WITH_CONFIGURED_LIMITS'
    if 'temporal_config' in path:return 'C','NEW_VERSIONED_RESEARCH_CONFIGURATION'
    if any(k in text for k in ('1000000000','1000000','10000','1e9','1e6','1e4','1000','1024')) and str(value) in ('1000000000','1000000','10000','1000','1024','1000000000.0','1000000.0','10000.0'):
        return 'A','UNIT_CONVERSION_OR_BOUND_REVIEW_CONTEXT'
    if any(k in text for k in ('sz_decimals','significant','tick_size','price_quantum','min_notional','min_order','fast','20','eip712','nonce')) and any(k in path for k in ('hyperliquid_spot','hyperliquid_snapshot_feed','hyperliquid_order_terms')):
        return 'B','VENUE_CONSTRAINT_NOT_RESEARCH_OVERRIDE'
    if any(k in text for k in ('timeout','retry','attempt','sleep','max_mib','max_rss','queue','max_events','max_frames','capacity','bytes','max_results','resource','max_stream','max_output')):
        return 'E','RUNTIME_BUDGET_OR_RETRY_POLICY_PRESERVED'
    if path.startswith('risk/'):
        return 'A','RISK_SAFETY_VALIDATION_OR_EXPLICIT_EXISTING_RULE_CONFIG'
    if path.startswith('quote_engine/') or any(k in text for k in ('fee','spacing','inventory','notional','volatility','quote_budget','max_loss','per_pair_quote','capital','drawdown')):
        return 'D','EXISTING_STRATEGY_OR_RISK_OWNER_NO_RESEARCH_OVERRIDE'
    if path.startswith('research/') or 'research_selector_v2' in path or 'pair_metrics_updated' in path:
        return 'C','FROZEN_LEGACY_RESEARCH_OR_FORMULA_PRESERVED; NEW_TEMPORAL_CONTRACT_SEPARATE'
    if isinstance(value,(int,float)) and value in (-1,0,1,2):return 'A','STRUCTURAL_BRANCH_INDEX_OR_BOUND_REVIEW_CONTEXT'
    return 'E','PRESERVED_RUNTIME_LITERAL; SEE_EXACT_CONTEXT_NOT_AUTOMATICALLY_A_TUNABLE'


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    paths=[]
    for folder in ('orchestration','market_data','quote_engine','risk'):
        paths.extend(f for f in (ROOT/folder).rglob('*.py') if not any('tests' in part for part in f.relative_to(ROOT).parts))
    for rel in ('research/research_files/research_evidence.py','research/research_files/hyperliquid_observation_profile.py',
                'research/research_files/hyperliquid_v2_evidence.py','research/research_files/hyperliquid_v2_channels.py',
                'research/research_files/hyperliquid_v2_plan.py','research/research_files/temporal_adapter.py',
                'pair_selection/selector_files/pair_metrics_updated.py','pair_selection/selector_files/research_selector_v2.py',
                'common/temporal_config.py','common/temporal_cadence.py','common/temporal_engine.py','common/temporal_stream.py',
                'research/research_files/temporal_disk_index.py','research/research_files/temporal_stream_io.py','research/run_temporal.py'):
        paths.append(ROOT/rel)
    rows=[]
    for path in sorted(set(paths)):
        rel=path.relative_to(ROOT).as_posix();text=path.read_text(encoding='utf-8-sig');lines=text.splitlines();tree=ast.parse(text)
        scopes=[(n.lineno,n.end_lineno,n.name) for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))]
        for n in ast.walk(tree):
            if not isinstance(n,ast.Constant) or type(n.value) not in (int,float,str):continue
            if type(n.value) is str and not re.fullmatch(r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?',n.value):continue
            candidates=[s for s in scopes if s[0]<=n.lineno<=s[1]];scope=min(candidates,key=lambda s:s[1]-s[0])[2] if candidates else '<module>'
            context=lines[n.lineno-1].strip();category,disposition=classify(rel,scope,context,n.value)
            rows.append(dict(file=rel,line=n.lineno,column=n.col_offset,scope=scope,literal=repr(n.value),category=category,
                disposition=disposition,context=context))
    result=dict(schema='STARK_HARDCODED_LITERAL_INDEX_V1',files=len(set(r['file'] for r in rows)),literals=len(rows),
        rules='OWNERSHIP_TRIAGE_NOT_A_PROOF_EVERY_LITERAL_IS_BEHAVIOURAL; COMPANION_MD_MANUALLY_REVIEWS_RELEVANT_CONSUMERS',rows=rows)
    a.output.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(dict(files=result['files'],literals=len(rows),categories={c:sum(r['category']==c for r in rows) for c in 'ABCDEF'})))


if __name__=='__main__':main()
