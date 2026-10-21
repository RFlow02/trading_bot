"""CONDITIONAL theorem experiment; this is NOT a Hyperliquid bucket adapter."""
from pathlib import Path
from fractions import Fraction as F
import random,json,hashlib,time
root=Path(__file__).resolve().parent;rng=random.Random(704913);rows=[];started=time.perf_counter()
for case in range(1000):
    exponent=(-20,-6,0,6,20)[case%5];scale=F(10)**exponent
    width=(F(1,200),F(1,50),F(7,100),F(11,100),F(1,5))[(case//5)%5]*scale
    side='BID' if case%2 else 'ASK';direction=-1 if side=='BID' else 1
    touch=F(100001 if side=='BID' else 100002,1000)*scale
    cutoff=touch*(1+F(direction,1000));band=(min(touch,cutoff),max(touch,cutoff))
    book=[(touch+direction*F(i,1000)*scale,F(rng.randrange(1,10**6),100)) for i in range(160)]
    # The SYNTHETIC contract is explicitly floor-to-grid and half-open [a,b).
    buckets={}
    for price,qty in book:
        a=(price//width)*width;b=a+width
        assert a<=price<b
        buckets[(a,b)]=buckets.get((a,b),F())+qty
    true=sum((p*q for p,q in book if band[0]<=p<=band[1]),F())
    lower=F();counts={'INTERNAL':0,'BOUNDARY':0,'EXTERNAL':0}
    for (a,b),qty in buckets.items():
        if band[0]<=a and b<=band[1]:
            lower+=a*qty;counts['INTERNAL']+=1
        elif b<band[0] or a>band[1]:counts['EXTERNAL']+=1
        else:counts['BOUNDARY']+=1
    assert 0<=lower<=true
    rows.append(dict(case=case,side=side,scale_exponent=exponent,bucket_width=str(width),band=list(map(str,band)),
        true_oracle_quote=str(true),conditional_lower_bound_quote=str(lower),bucket_classes=counts,
        full_book_sha256=hashlib.sha256(json.dumps([[str(p),str(q)] for p,q in book]).encode()).hexdigest()))
result=dict(status='CONDITIONAL_THEOREM_VERIFIED_SYNTHETIC_NOT_HYPERLIQUID',cases=len(rows),overstatements=0,
    assumptions=['Certified constituent interval for every bucket','Exact total size','Known same-snapshot true touch',
                 'Nonnegative sizes','Disjoint buckets; no duplicate liquidity'],
    missing_for_hyperliquid=['Official bucket intervals and inclusivity','Same-state touch bounds and semantics',
                            'Verifiable size/constituent relationship'],
    operational_use=False,exact_full_band_depth=None,elapsed_seconds=time.perf_counter()-started,
    code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),rows=rows)
(root/'analysis/CONDITIONAL_BUCKET_ORACLE.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps({k:v for k,v in result.items() if k!='rows'},indent=2))
