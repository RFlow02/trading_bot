"""Optional G9 standalone, bounded public GET evidence sampler.

Default command only validates configuration. --live is an explicit operator
action, never invoked by the Paper runner or the offline qualification pipeline.
No credentials, private API, retries or shared live-loop state are accepted.
"""
import argparse
from dataclasses import asdict
import hashlib
import json
import math
import os
from pathlib import Path
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler

from market_data.market_files.mexc_feed_evidence import sample_receive_clock
from .evidence import save
from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import seal

URL='https://api.mexc.com/api/v3/trades?symbol=ETHUSDT&limit=1000'


def validate(config):
    if type(config) is not dict or set(config)!={'schema','duration_s','interval_s','max_requests','max_response_bytes','max_total_bytes','timeout_s'}:
        raise ValueError('complete bounded sampler config required')
    if config['schema']!='STARK_FWD_REST_SAMPLER_V1':
        raise ValueError('unknown sampler schema')
    for name,lo,hi in (('duration_s',1,7200),('interval_s',60,60),('max_requests',1,120),
                       ('max_response_bytes',1024,1<<20),('max_total_bytes',1024,128<<20),('timeout_s',1,20)):
        if type(config[name]) is not int or not lo<=config[name]<=hi:
            raise ValueError('invalid sampler bound: '+name)
    if config['max_requests']<math.ceil(config['duration_s']/config['interval_s']):
        raise ValueError('request budget cannot cover the declared horizon')
    return config


def fetch(cap, timeout):
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    request=Request(URL,method='GET',headers={'Accept':'application/json'})
    with build_opener(NoRedirect()).open(request,timeout=timeout) as response:
        # Refuse redirects away from the sole explicitly public allowlisted URL.
        if response.url!=URL:
            raise ValueError('sampler redirect forbidden')
        return response.read(cap+1)


def sample(config,output,*,request=fetch,clock=sample_receive_clock,wait=time.sleep):
    config=validate(config)
    out=Path(output).resolve()
    out.mkdir(parents=True,exist_ok=False)
    save(out/'config.json',config)
    start=clock().monotonic_after_ns
    used=attempts=0
    with (out/'rest_trades.ndjson').open('xb') as journal:
        for index in range(math.ceil(config['duration_s']/config['interval_s'])):
            due=start+index*config['interval_s']*1_000_000_000
            before=clock()
            if before.monotonic_after_ns<due:
                wait((due-before.monotonic_after_ns)/1_000_000_000)
                before=clock()
            if before.monotonic_after_ns>=start+config['duration_s']*1_000_000_000:
                break
            row=dict(index=index+1,url=URL,method='GET',before=asdict(before),status='REQUEST_FAILED')
            attempts+=1
            try:
                raw=request(config['max_response_bytes'],config['timeout_s'])
                if type(raw) is not bytes or len(raw)>config['max_response_bytes']:
                    raise ValueError('response byte capacity exceeded; response incomplete')
                if used+len(raw)>config['max_total_bytes']:
                    raise ValueError('total byte capacity exceeded')
                path=out/f'response_{index+1:04d}.raw.json'
                with path.open('xb') as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                used+=len(raw)
                row.update(status='RECEIVED',raw_file=path.name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
                if type(json.loads(raw)) is not list:
                    raise ValueError('public trades response is not an array')
            except (OSError,ValueError) as error:
                row.update(status='REJECTED',error=f'{type(error).__name__}: {error}')
            row['after']=asdict(clock())
            journal.write((json.dumps(row,sort_keys=True,separators=(',',':'))+'\n').encode())
            journal.flush()
            os.fsync(journal.fileno())
            if row['status']!='RECEIVED':
                break
    result=dict(attempts=attempts,raw_bytes=used,independent_process=True,no_retry=True,
                trade_completeness='NOT_EVALUABLE',maker_execution_semantics='NOT_EVALUABLE')
    save(out/'SUMMARY.json',result)
    seal(out)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--config',required=True)
    p.add_argument('--output')
    p.add_argument('--live',action='store_true')
    a=p.parse_args()
    config=validate(json.loads(Path(a.config).read_bytes()))
    if a.live:
        if not a.output:
            p.error('--live requires an exclusive output directory')
        print(json.dumps(sample(config,a.output)))
    else:
        print(json.dumps(dict(status='VALID_OFFLINE_ONLY',requests=config['max_requests'],network=False)))


if __name__=='__main__':
    main()
