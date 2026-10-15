"""Derive an ex-post owned-top reference from a verified converted live bundle."""
import argparse
import json
from pathlib import Path

from research.ER05_E2A_TEMPORAL_ACQUISITION.capture import seal,sha256_file
from research.ER05_E3B_CAUSAL_PAPER_INTEGRATION.native import build_catalog
from research.ER05_E3B_NATIVE_TEMPORAL_QUALIFICATION.source import NativeSource
from research.ER05_E3B4_ECONOMIC_DIAGNOSTICS.economics import venue_reference
from .evidence import save
from .offline import offline_only


def build(bundle,output):
    bundle,out=Path(bundle),Path(output)
    if out.resolve().is_relative_to(bundle.resolve()) or bundle.resolve().is_relative_to(out.resolve()):
        raise ValueError('reference output must be separate from original bundle')
    conversion=json.loads((bundle/'SUMMARY.json').read_bytes())
    source=NativeSource(bundle)
    end_exchange=end_receive=0
    for frame in source:
        end_receive=frame.receipt.clock.monotonic_after_ns
        end_exchange=max(end_exchange,frame.envelope.send_time_ms,
                         *(t.exchange_timestamp_ms for t in frame.envelope.trades))
    out.mkdir(parents=True,exist_ok=False)
    catalog=build_catalog(source,out,end_exchange_ms=end_exchange,end_receive_ns=end_receive,max_events=8_000_000)
    save(out/'CATALOG.json',catalog)
    ref=venue_reference(out,'ETH/USDT',end_exchange)
    save(out/'OWNED_MID_SERIES.json',dict(times=ref['times'],mids=[str(m) for m in ref['mids']],end_ms=ref['end_ms']))
    save(out/'REFERENCE.json',dict(schema='STARK_FWD_OWNED_REFERENCE_V1',
        original_causal_frames_sha256=conversion['original_causal_frames_sha256'],
        bundle_manifest_sha256=sha256_file(bundle/'manifest.json'),
        reference='OWNED_TOP_PUBLICATION_PROXY',domain='EXCHANGE_PUBLICATION_TIME',
        limitation='different book builder from the live causal owner; L3 differences require classification'))
    seal(out)
    return dict(status='DERIVED_VERIFIED_SOURCE',owned_tops=len(ref['times']))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle',required=True)
    p.add_argument('--output',required=True)
    a=p.parse_args()
    with offline_only():
        print(json.dumps(build(a.bundle,a.output)))


if __name__=='__main__':
    main()
