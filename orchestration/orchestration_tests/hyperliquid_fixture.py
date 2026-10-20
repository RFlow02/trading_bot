"""Declared synthetic integration data; never public qualification evidence."""
import copy
from pathlib import Path
from market_data.market_tests.test_hyperliquid_spot import META
from orchestration.hyperliquid_policy import CampaignConfig,QUALIFICATION_SOURCES,ROOT
from orchestration.contracts import source_manifest,canonical_sha256
from orchestration.orchestration_tests.test_hyperliquid_portfolio import SELECTOR
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from orchestration.hyperliquid_campaign import HyperliquidCampaign

WALL=900000*90


def header(authorized=True):
    meta=copy.deepcopy(META);meta['universe']=meta['universe'][1:]
    data=[meta,[dict(coin=p['name'],midPx='100',dayNtlVlm='100000') for p in meta['universe']]]
    candles=[dict(t=k*900000,T=(k+1)*900000-1,c='100') for k in range(90)]
    cfg=CampaignConfig(observation_seconds=10,max_pairs=2,virtual_quote='2000',per_pair_quote='1000',
        paper_trial_authorized=authorized,selector=SELECTOR,reorder_ms=500)
    return dict(schema='STARK_HL_CAMPAIGN_HEADER_V1',data_origin='SYNTHETIC_TEST_ONLY',
        config=cfg.payload(),metadata=data,metadata_known_at_ms=WALL,
        universe_policy=dict(network='mainnet',quote_token_id=META['tokens'][0]['tokenId'],min_day_notional='1',max_candidates=2),
        candles={p['name']:candles for p in meta['universe']},
        qualification_receipt=dict(status='OFFLINE_QUALIFIED',scope='SYNTHETIC_FIXTURE_ONLY',
            network='mainnet',policies=['U1','H1','TRADITIONAL','U2'],
            profile_sha256=canonical_sha256(dict(selector=cfg.selector,freshness_ms=cfg.freshness_ms)),
            source_manifest_sha256=source_manifest(ROOT,QUALIFICATION_SOURCES)['sha256']))


def frames(seconds=20):
    for tick in range(seconds*2+1):
        dt=tick*500
        for coin in ('@1','@107'):
            def frame(channel,data,extra=0):
                return dict(channel=channel,data=data,received_ms=1000000+dt+extra,
                    received_wall_ms=WALL+dt+extra,processing_ms=1000000+dt+extra,processing_wall_ms=WALL+dt+extra)
            size=str(100+tick%2*10)
            yield frame('l2Book',dict(coin=coin,time=WALL+dt,
                levels=[[dict(px='99',sz=size,n=1),dict(px='98',sz='100',n=1)],
                        [dict(px='101',sz=size,n=1),dict(px='102',sz='100',n=1)]]))
        for coin in ('@1','@107'):
            yield dict(channel='trades',data=[dict(coin=coin,time=WALL+dt+100,tid=tick*2,
                side='A',px='98.9',sz='0.5'),dict(coin=coin,time=WALL+dt+100,tid=tick*2+1,
                side='B',px='101.1',sz='0.5')],received_ms=1000000+dt+100,received_wall_ms=WALL+dt+100,
                processing_ms=1000000+dt+100,processing_wall_ms=WALL+dt+100)
        for coin in ('@1','@107'):
            yield dict(channel='bbo',data=dict(coin=coin,time=WALL+dt+100,
                bbo=[dict(px='99',sz='100',n=1),dict(px='101',sz='100',n=1)]),
                received_ms=1000000+dt+100,received_wall_ms=WALL+dt+100,
                processing_ms=1000000+dt+100,processing_wall_ms=WALL+dt+100)


def run_fixture(root,authorized=True,seconds=20):
    h=header(authorized);capture=HyperliquidRecording(Path(root)/'capture',header=h)
    campaign=HyperliquidCampaign(Path(root)/'runtime',h,capture)
    for frame in frames(seconds):campaign.process(frame)
    report=campaign.finish();capture.close()
    return report
