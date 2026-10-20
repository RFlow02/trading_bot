from pathlib import Path
import ast,hashlib,json,sys,importlib,time
root=Path(__file__).resolve().parent;baseline=root/'baseline';current=root/'checkout'
mapping={
'market_data/market_files/mexc_client.py':('common/market_primitives.py',['calculate_depth','find_pre_trade_mid','is_state_fresh','is_state_ready']),
'market_data/market_files/market_observer.py':('common/observation_samples.py',['create_observation_buffer','consume_trade_events','record_market_state','build_markout_samples','build_post_fill_move_samples']),
'research/research_files/research_recording.py':('common/research_encoding.py',['encoded','digest']),
'recovery/recovery_files/supervised_trial.py':('common/canonical_digest.py',['canonical_sha256'])}
proof={}
for old,(new,names) in mapping.items():
    a=ast.parse((baseline/old).read_text(encoding='utf-8'));b=ast.parse((current/new).read_text(encoding='utf-8'))
    for name in names:
        x=next(n for n in a.body if isinstance(n,ast.FunctionDef) and n.name==name)
        y=next(n for n in b.body if isinstance(n,ast.FunctionDef) and n.name==name)
        dump=ast.dump(x,include_attributes=False)
        assert dump==ast.dump(y,include_attributes=False),name
        proof[name]=dict(baseline=old,current=new,ast_sha256=hashlib.sha256(dump.encode()).hexdigest(),exact=True)
(root/'Q04_EXACT_BODY_PROOF.json').write_text(json.dumps(proof,indent=2),encoding='utf-8')
print('Exact AST bodies/signatures/defaults:',len(proof))
