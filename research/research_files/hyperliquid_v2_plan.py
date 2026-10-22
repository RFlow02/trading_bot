"""Fixed design, resource preflight and token-ID typing for HL Research V2.

No ticker heuristics or MEXC category conversion. A local classification registry
is an explicit, pinned evidence claim; unknown nature never defaults to crypto.
"""
from dataclasses import dataclass,asdict
from decimal import Decimal as D
from pathlib import Path
import hashlib,json,math,re
from common.research_encoding import encoded,digest
from common.source_clock import source_contract,STRICT_SOURCE_TIME
from research.research_files.research_evidence import read_json
from orchestration.hyperliquid_policy import CampaignConfig
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
from oms.oms_files.hyperliquid_order_terms import price_quantum
from research.research_files.hyperliquid_clock import PLAN_V2,CONTRACT,modern,MAX_PREFLIGHT

SCHEMA='STARK_HL_RESEARCH_V2_PLAN_V1'
ALLOWED_NATURES=frozenset({'NATIVE_CHAIN_TOKEN','NATIVE_PROTOCOL_TOKEN'})


@dataclass(frozen=True)
class ResearchLimits:
    ticker_ms:int=8000
    depth_ms:int=8000
    trade_ms:int=8000
    sample_ms:int=500
    depth_band_bps:float=10.
    max_frames:int=30000
    max_events:int=60000
    max_campaign_events:int=200000
    max_evidence_mib:int=128
    max_mib:int=128
    max_rss_mib:int=768
    queue_size:int=256
    def __post_init__(self):
        for key in ('ticker_ms','depth_ms','trade_ms','sample_ms','max_frames','max_events','max_campaign_events','max_evidence_mib','max_mib','max_rss_mib','queue_size'):
            if type(getattr(self,key)) is not int or getattr(self,key)<=0:raise ValueError('positive exact Research limits required')
        if not 200<=self.sample_ms<=2000 or not 1<=self.queue_size<=256:raise ValueError('checkpoint/queue range')
        if not 1<=self.max_mib<=512 or not 128<=self.max_rss_mib<=4096:raise ValueError('bounded storage/RSS required')
        if self.max_frames>100000 or self.max_events>200000:raise ValueError('event count budget too large')
        if self.max_campaign_events>200000 or not 1<=self.max_evidence_mib<=256:raise ValueError('campaign event/evidence budget too large')
        if any(v>60000 for v in self.freshness):raise ValueError('Research freshness exceeds 60s')
        if type(self.depth_band_bps) not in (int,float) or not math.isfinite(self.depth_band_bps) or not 0<self.depth_band_bps<=1000:
            raise ValueError('full-band depth geometry required')
    @property
    def freshness(self):return (self.ticker_ms,self.depth_ms,self.trade_ms)


def validate_plan(plan):
    if type(plan) is not dict or plan.get('schema') not in (SCHEMA,PLAN_V2):raise ValueError('HL V2 fixed plan required')
    if ((modern(plan) and plan.get('clock_contract')!=CONTRACT)
            or (not modern(plan) and 'clock_contract' in plan)):
        raise ValueError('HL_EXPLICIT_CLOCK_PLAN_VERSION_REQUIRED')
    if source_contract(plan)!=STRICT_SOURCE_TIME and not modern(plan):
        raise ValueError('SOURCE_TIME_CAPTURE_REQUIRES_CLOCK_PLAN_V2')
    from research.research_files.hyperliquid_observation_profile import data_profile
    data_profile(plan)
    if plan.get('purpose') not in ('EXPLORATORY','VALIDATION','SYNTHETIC_TEST_ONLY'):raise ValueError('explicit data origin/purpose required')
    if type(plan.get('preregistered')) is not bool or type(plan.get('terminal_budget')) is not bool:raise ValueError('explicit fixed design declarations')
    if not plan.get('id') or not plan.get('clock_domain_id'):raise ValueError('named plan/clock domain required')
    if type(plan.get('created_wall_ms')) is not int or plan['created_wall_ms']<1:raise ValueError('plan creation clock required')
    windows=plan.get('windows');instruments=plan.get('instruments')
    if type(windows) is not list or not 1<=len(windows)<=12:raise ValueError('1..12 fixed windows required')
    if type(instruments) is not list or not 1<=len(instruments)<=6:raise ValueError('1..6 frozen instruments required')
    parsed=[HyperliquidSpotInstrument.from_payload(i) for i in instruments]
    if len({i.coin for i in parsed})!=len(parsed) or any(i.network!='mainnet' for i in parsed):raise ValueError('unique mainnet public identities required')
    from pair_selection.selector_files.hyperliquid_discovery import discover,UniversePolicy,USDC_TOKEN_ID
    if any(i.quote_token_id!=USDC_TOKEN_ID for i in parsed):raise ValueError('V2 U1 only qualifies the exact USDC quote token')
    discovery=plan.get('discovery',{})
    if not 0<discovery.get('metadata_known_at_ms',0)<=plan['created_wall_ms']:raise ValueError('metadata must precede plan freeze')
    universe=discover(discovery['metadata'],UniversePolicy(**discovery['universe_policy']),known_at_ms=discovery['metadata_known_at_ms'])
    observed={r['coin']:r['instrument'] for r in universe['universe'] if not r['reasons']}
    if any(observed.get(i.coin)!=i.payload() for i in parsed):raise ValueError('frozen discovery identity/admission differs')
    seen=set();last=-1
    limits=ResearchLimits(**plan['research_limits']);cfg=CampaignConfig(**plan['paper_config'])
    if 'temporal_config' in plan:
        from common.temporal_config import TemporalConfig
        temporal=TemporalConfig.from_payload(plan['temporal_config'])
        if temporal.max_output_bytes>limits.max_evidence_mib*1024*1024:
            raise ValueError('temporal per-window output exceeds campaign evidence budget')
    from research.research_files.hyperliquid_observation_profile import OBSERVATION_PROFILE
    if data_profile(plan)==OBSERVATION_PROFILE and limits.max_events>100000:
        raise ValueError('quote projection may at most double the 100000 normalized event budget')
    if cfg.policy!='U1':raise ValueError('V2 admission is qualified for U1 only; no new U2')
    checkpoints=0;duration=0
    if limits.max_events*len(windows)>limits.max_campaign_events:raise ValueError('aggregate campaign event preflight exceeded')
    for w in windows:
        if (set(w)!={'id','regime','start_wall_ms','end_wall_ms'} or not isinstance(w['id'],str)
                or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}',w['id']) or w['id'] in seen):
            raise ValueError('unique fixed window envelope required')
        seen.add(w['id'])
        a,b=w['start_wall_ms'],w['end_wall_ms']
        if type(a) is not int or type(b) is not int or not 0<a<b or a<=last or b-a>1200000:raise ValueError('nonoverlapping windows <=1200s required')
        if a<=plan['created_wall_ms']:raise ValueError('plan must precede every acquisition window')
        previous=plan['created_wall_ms'] if last<0 else last
        if modern(plan) and (a-previous)//10000+200>=MAX_PREFLIGHT:
            raise ValueError('HL_CLOCK_PREFLIGHT_DESIGN_BUDGET')
        if type(w['regime']) is not str or not w['regime']:raise ValueError('regime must be declared before observations')
        if plan['purpose']=='VALIDATION' and w['regime']!='UTC_'+str((a//3600000%24)//8):raise ValueError('validation uses preregistered UTC8h temporal regimes')
        if plan['purpose']=='VALIDATION' and (a//28800000)!=(b//28800000):raise ValueError('window crosses declared UTC regime')
        count=(b-a)//limits.sample_ms+2
        if count>4096:raise ValueError('V2 checkpoint row budget exceeded before network')
        checkpoints=max(checkpoints,count*len(parsed));duration+=b-a;last=b
    if plan['purpose']=='VALIDATION' and (len(windows)<3 or len({w['regime'] for w in windows})<2):
        raise ValueError('validation requires >=3 windows and >=2 actual UTC regimes')
    if checkpoints*1400>8*1024*1024:raise ValueError('conservative checkpoint byte estimate exceeds native8MiB')
    economic=plan.get('economic_policy',{})
    required=('roundtrip_fee_bps','unwind_budget_bps','latency_budget_bps','minimum_margin_bps','max_kish_concentration','minimum_regime_median_bps','maximum_age_ms')
    if set(economic)!=set(required):raise ValueError('complete preregistered economic scenario required')
    for key in required:
        value=economic[key]
        if type(value) not in (int,float) or not math.isfinite(value):raise ValueError('finite economic scenario required')
    if (min(economic[k] for k in ('roundtrip_fee_bps','unwind_budget_bps','latency_budget_bps'))<0 or economic['minimum_margin_bps']<=0
            or not 0<economic['max_kish_concentration']<=1 or not 0<economic['maximum_age_ms']<=86400000):raise ValueError('nonvacuous economic bounds required')
    if economic['roundtrip_fee_bps']<max(0,float(D(cfg.maker_fee_rate)))*20000:raise ValueError('economic fee cannot understate execution scenario')
    if D(cfg.maker_fee_rate)<D('.0004') or economic['roundtrip_fee_bps']<8:
        raise ValueError('unverified public fee scenario cannot assume tier discounts or rebates')
    if type(plan.get('classification_registry')) is not dict:raise ValueError('explicit classification registry required')
    for entry in plan['classification_registry'].values():
        if type(entry) is not dict or type(entry.get('checked_wall_ms')) is not int or not 0<entry['checked_wall_ms']<=plan['created_wall_ms']:
            raise ValueError('classification must be pinned before plan creation')
    return dict(checkpoint_rows_per_window_upper_bound=checkpoints,
        checkpoint_bytes_estimate=checkpoints*1400,raw_payload_bytes_per_window=limits.max_mib*1024*1024,
        physical_disk_upper_bound=(4*limits.max_mib*1024*1024+4*1024*1024)*len(windows),
        serialized_state_and_events_upper_bound=2*limits.max_mib*1024*1024+8*1024*1024,
        max_events_per_window=limits.max_events,max_frames_per_window=limits.max_frames,
        max_campaign_events=limits.max_campaign_events,max_campaign_evidence_bytes=limits.max_evidence_mib*1024*1024,
        process_rss_soft_stop_bytes=limits.max_rss_mib*1024*1024,
        memory_semantics='STRUCTURAL_COUNTS_AND_MONITORED_RSS_SOFT_STOP_NOT_OS_RESERVATION',
        observation_seconds=duration/1000,elapsed_wall_seconds=(last-windows[0]['start_wall_ms'])/1000)


def load_plan(path,sha256):
    path=Path(path)
    if path.stat().st_size>1024*1024:raise ValueError('plan file exceeds byte budget')
    raw=path.read_bytes()
    if len(raw)>1024*1024 or hashlib.sha256(raw).hexdigest()!=sha256:raise ValueError('fixed plan byte budget/digest differs')
    plan=read_json(path,1024*1024);validate_plan(plan)
    return plan


def classify_hl(market,admission,registry):
    try:instrument=HyperliquidSpotInstrument.from_payload(market['instrument'])
    except (ValueError,KeyError,TypeError):return dict(status='UNKNOWN',reason='HL_IDENTITY_UNAVAILABLE')
    if admission.get('status')!='PASS' or admission.get('symbol')!=instrument.coin:return dict(status='EXCLUDED',reason='HL_ADMISSION_NOT_PASS')
    entry=registry.get(instrument.base_token_id)
    if type(entry) is not dict:return dict(status='UNKNOWN',reason='HL_ASSET_NATURE_UNVERIFIED',instrument=instrument.payload())
    if entry.get('nature')=='TOKENIZED_ASSET':return dict(status='EXCLUDED',reason='UNSUPPORTED_TOKENIZED_ASSET')
    if (entry.get('nature') not in ALLOWED_NATURES or entry.get('network')!=instrument.network
            or not entry.get('evidence') or type(entry.get('checked_wall_ms')) is not int):
        return dict(status='UNKNOWN',reason='HL_CLASSIFICATION_EVIDENCE_MISSING_OR_UNSUPPORTED')
    return dict(status='HL_SPOT_RESEARCH_CLASSIFIED',nature=entry['nature'],instrument=instrument.payload(),
        evidence=entry['evidence'],classification_sha256=digest(entry),
        classification_authority='PINNED_TOKEN_ID_REGISTRY_CLAIM_NOT_VENUE_TAG_TRANSLATION')


def dynamic_tick(market):
    try:return float(price_quantum(D(str(market['mid'])),market['instrument']['sz_decimals']))
    except (KeyError,ValueError,ArithmeticError):return None
