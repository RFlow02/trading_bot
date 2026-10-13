"""Outcome-blind inventory. No Paper, quotes, execution or network imports."""
from pathlib import Path
import collections, hashlib, json
from datetime import datetime, timezone
OUT=Path(__file__).resolve().parent
BASE=Path(r'C:\Users\flavi\Documents\Python\Progetti')
WORKSPACE=Path(r'C:\Users\flavi\.codex\.chatgpt-projects\g-p-6a9c6fde5e58819199b2a9af42d34eee')
ROOTS=[BASE/n for n in ('trading_bot','stark_evidence','stark_runtime','stark_consent_registry')]+[WORKSPACE]
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def loads(p):return json.loads(p.read_text(encoding='utf-8-sig'))
paths=[]
for root in ROOTS:
    for p in root.rglob('*'):
        if p.is_file() and p.suffix in ('.jsonl','.ndjson') and not ({'.git','.venv','__pycache__','baseline_code','copy','package','commit_docs','stage'} & set(p.parts)):
            paths.append(p)
inventory=[]; candidates=[]
for p in sorted(set(paths)):
    with p.open(encoding='utf-8-sig') as f:
        first=next(f,'')
    try:first=json.loads(first)
    except (ValueError,TypeError):continue
    kind='VALIDATED_OR_LEGACY' if first.get('record_type')=='SESSION_START' else 'NATIVE_FRAMES' if 'receipt' in first and 'envelope' in first else 'DERIVED_OR_LIFECYCLE'
    inventory.append({'path':str(p),'bytes':p.stat().st_size,'class':kind})
    if kind!='DERIVED_OR_LIFECYCLE':candidates.append((p,kind))
rows=[]
for p,kind in candidates:
    row={'path':str(p),'sha256':sha(p),'bytes':p.stat().st_size,'class':kind}
    counts=collections.Counter(); stats={}; start=None; end=None
    previous={}; seen_trade={}; keys=collections.Counter(); prior_prefix='0'*64
    problems=collections.Counter(); examples={}
    with p.open(encoding='utf-8-sig') as f:
        for line_no,line in enumerate(f,1):
            r=json.loads(line)
            if kind=='VALIDATED_OR_LEGACY':
                t=r.get('record_type');counts[t]+=1
                if t=='SESSION_START':start=r
                if t=='SESSION_END':end=r
                sym=r.get('symbol');timing=r.get('timing') or {}; pay=r.get('payload') or {}
                if not sym or t not in ('MARKET_BOOK','MARKET_TICKER','MARKET_TRADE'):continue
                ns=timing.get('local_received_monotonic_ns');ex=timing.get('exchange_timestamp_ms')
                if sym not in examples:examples[sym]={}
                examples[sym].setdefault(t,{'line':line_no,'timing_keys':list(timing),'payload_keys':list(pay),'timing':timing})
                st=stats.setdefault(sym,{'counts':{},'first_receive_ns':ns,'last_receive_ns':ns,'first_exchange_ms':ex,'last_exchange_ms':ex,'trade_ids_present':0,'trades_without_id':0,'book_nonce_regressions':0,'book_lineages':set(),'book_max_gap_ns':0})
                st['counts'][t]=st['counts'].get(t,0)+1
                if ns is not None:
                    if st['first_receive_ns'] is None:st['first_receive_ns']=ns
                    st['last_receive_ns']=max(st['last_receive_ns'] or ns,ns)
                if ex is not None:st['first_exchange_ms']=min(st['first_exchange_ms'] or ex,ex);st['last_exchange_ms']=max(st['last_exchange_ms'] or ex,ex)
                if t=='MARKET_TRADE':
                    identity=pay.get('public_trade_id') or pay.get('trade_id') or pay.get('id')
                    st['trade_ids_present' if identity is not None else 'trades_without_id']+=1
                if t=='MARKET_BOOK':
                    prev=previous.get(sym)
                    if prev:
                        if ns is not None and prev[0] is not None:st['book_max_gap_ns']=max(st['book_max_gap_ns'],ns-prev[0])
                        if pay.get('nonce') is not None and prev[1] is not None and pay['nonce']<=prev[1]:st['book_nonce_regressions']+=1
                    previous[sym]=(ns,pay.get('nonce'));st['book_lineages'].add(pay.get('book_lineage_id'))
            else:
                rc=r['receipt'];env=r['envelope'];av=r['available_at'];sym=env['symbol'];counts[r['disposition']]+=1
                st=stats.setdefault(sym,{'frames':0,'first_receive_ns':rc['clock']['monotonic_before_ns'],'last_receive_ns':rc['clock']['monotonic_after_ns'],'first_exchange_ms':env['send_time_ms'],'last_exchange_ms':env['send_time_ms'],'first_active_available_ns':None,'last_active_available_ns':None,'depth_applied_active':0,'top_present':0,'accepted_trades':0,'missing_trade_ids':0,'duplicate_accepted_ids':0,'max_receipt_to_available_ms':0,'max_active_receipt_to_available_ms':0})
                st['frames']+=1;st['last_receive_ns']=rc['clock']['monotonic_after_ns'];st['last_exchange_ms']=env['send_time_ms']
                if rc['sequence']!=sum(v['frames'] for v in stats.values()):problems['receipt_sequence_gap']+=1
                raw=bytes.fromhex(rc['frame']['hex'])
                if hashlib.sha256(raw).hexdigest()!=env['raw_sha256']:problems['raw_sha_mismatch']+=1
                semantic=[rc['source_id'],rc['provenance'],rc['transport_generation'],rc['sequence'],env['raw_sha256'],r['disposition'],r['accepted_trade_indices'],r['book_nonce'],r['book_state']]
                prior_prefix=hashlib.sha256(bytes.fromhex(prior_prefix)+json.dumps(semantic,separators=(',',':'),ensure_ascii=True).encode()).hexdigest()
                if prior_prefix!=r['prefix_sha256']:problems['prefix_mismatch']+=1
                delay=(av['monotonic_after_ns']-rc['clock']['monotonic_before_ns'])/1e6
                st['max_receipt_to_available_ms']=max(st['max_receipt_to_available_ms'],delay)
                if r['book_state']=='ACTIVE':
                    st['first_active_available_ns']=st['first_active_available_ns'] or av['monotonic_before_ns'];st['last_active_available_ns']=av['monotonic_after_ns']
                    st['max_active_receipt_to_available_ms']=max(st['max_active_receipt_to_available_ms'],delay)
                st['depth_applied_active']+=int(env.get('depth') is not None and r['disposition']=='APPLIED' and r['book_state']=='ACTIVE')
                st['top_present']+=int(r.get('top') is not None)
                for i in r['accepted_trade_indices']:
                    st['accepted_trades']+=1;tid=env['trades'][i].get('trade_id')
                    if tid is None:st['missing_trade_ids']+=1
                    elif (sym,tid) in seen_trade:st['duplicate_accepted_ids']+=1
                    else:seen_trade[(sym,tid)]=1
                keys.update(r.keys())
    for sym,st in stats.items():
        if isinstance(st.get('book_lineages'),set):st['book_lineages']=sorted(st['book_lineages'],key=str)
        st['receive_span_seconds']=(st['last_receive_ns']-st['first_receive_ns'])/1e9 if st['first_receive_ns'] is not None and st['last_receive_ns'] is not None else None
        if kind=='NATIVE_FRAMES':st['active_span_seconds']=(st['last_active_available_ns']-st['first_active_available_ns'])/1e9 if st['first_active_available_ns'] else 0
    row.update(counts=dict(counts),symbols=stats,examples=examples,problems=dict(problems))
    if start:row.update(session_id=start['session_id'],session_start=start['payload'],session_end=end.get('payload') if end else None)
    else:row['frame_keys']=list(keys)
    summary=p.with_name('capture.summary.json') if p.name=='capture.raw.jsonl' else p.with_name(p.name.replace('.raw.jsonl','.summary.json')) if p.name.endswith('.raw.jsonl') else p.parent/'summary.json'
    if summary.exists():
        row['summary_path']=str(summary);row['summary_sha256']=sha(summary)
        saved=loads(summary)
        row['summary']=saved if kind=='VALIDATED_OR_LEGACY' else {k:v for k,v in saved.items() if k in ('decision','paper_qualified','execution_enabled','status','exit_status','completion','clock_probe','clock','clock_qualification','native_trial','qualification','counts','errors','feed','public_rest','closure','halt','trial','frame_conservation','source_pins_verified','snapshot_requests','active_since_ns','stop_reason','feed_horizon_ms','supervisor_errors','feed_acquisition_qualified','driver_failure','book_status','unresolved_on_close','q0','evidence_verification')}
        if kind=='NATIVE_FRAMES':
            diag=saved.get('supervised_diagnostics',{})
            row['native_diagnostics']={k:diag[k] for k in ('clock_selection','local_discipline_declaration','trade_comparison','rest','adapter') if k in diag}
    if kind=='NATIVE_FRAMES':row['companion_files']=[x.name for x in p.parent.iterdir() if x.is_file()]
    rows.append(row)
probes=[]
for root in ROOTS:
    for p in root.rglob('result.json'):
        if {'baseline_code','copy','package'} & set(p.parts):continue
        try:r=loads(p)
        except ValueError:continue
        if r.get('mode')!='DRIVER' or not (p.parent/'receipts.json').is_file():continue
        receipts=loads(p.parent/'receipts.json')
        probes.append({'path':str(p),'sha256':sha(p),'source_id':r.get('source_id'),'stop_reason':r.get('stop_reason'),
            'driver_failure':r.get('driver_failure'),'receipt_count':len(receipts),'receipt_sha256':sha(p.parent/'receipts.json'),
            'receipt_span_seconds':(receipts[-1]['clock']['monotonic_after_ns']-receipts[0]['clock']['monotonic_before_ns'])/1e9 if receipts else 0,
            'snapshot_count':len(r.get('snapshots',[])),'driver_digest':r.get('driver_digest'),
            'effective_availability_in_receipts':all('available_at' in v for v in receipts)})
groups=collections.defaultdict(list)
for r in rows:groups[r['sha256']].append(r['path'])
result={'created_utc':datetime.now(timezone.utc).isoformat(),'root_paths':list(map(str,ROOTS)),'inventory':inventory,'candidate_count':len(rows),'unique_capture_hashes':len(groups),'same_bytes_groups':[v for v in groups.values() if len(v)>1],'captures':rows,'driver_probes':probes,'economic_outcomes_computed':False}
(OUT/'DATA_AUDIT.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
print('Inventoried:',len(inventory),'Candidates:',len(rows))
print('Unique capture hashes:',len(groups),'Driver probes:',len(probes))
