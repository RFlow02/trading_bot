"""Explicit experimental HL Paper thresholds and native registry admission.
No MEXC configuration is imported, relaxed, or replaced. No live capability.
"""
from dataclasses import dataclass,asdict
from decimal import Decimal as D
from pathlib import Path
from datetime import datetime,timezone
import json
from market_data.market_files.hyperliquid_spot import HyperliquidSpotInstrument
from orchestration.instrument_registry import InstrumentRegistry,CAPABILITIES
from orchestration.contracts import source_manifest,canonical_sha256
from risk.risk_files.risk_config import RiskConfig,RuleConfig,LimitConfig,InventoryMaxConfig,RejectBurstConfig,StaleConfig
from risk.risk_files.risk_models import RiskAction as A,UnavailablePolicy as U

ROOT=Path(__file__).resolve().parents[1]
_INITIAL_SOURCE_LIST=(
 'orchestration/hyperliquid_policy.py','orchestration/hyperliquid_campaign.py',
 'orchestration/instrument_registry.py','orchestration/portfolio.py',
 'integration/integration_files/hyperliquid_paper.py','integration/integration_files/paper_decision_cycle.py',
 'integration/integration_files/hyperliquid_campaign_session.py',
 'quote_engine/quote_files/u1_faithful.py','quote_engine/quote_files/anchored_grid.py',
 'market_data/market_files/hyperliquid_spot.py','market_data/market_files/hyperliquid_events.py',
 'market_data/market_files/hyperliquid_public.py','market_data/market_files/pine_kama.py',
 'pair_selection/selector_files/hyperliquid_discovery.py','pair_selection/selector_files/hyperliquid_observer.py',
 'oms/oms_files/hyperliquid_order_terms.py','oms/oms_files/execution_event_ledger.py',
 'paper_execution/paper_files/paper_exchange.py','accounting/accounting_files/accounting_engine.py',
 'replay/replay_files/hyperliquid_recording.py')
# Pin transitive runtime dependencies too: a Risk/normalizer/replay change must
# invalidate the receipt just as a policy change does. Normalize via native manifest.
QUALIFICATION_SOURCES=tuple(sorted({p.relative_to(ROOT).as_posix()
    for folder in ('common','accounting','integration','market_data','oms','orchestration',
                   'pair_selection','paper_execution','quote_engine','recovery','replay','research','risk')
    for p in (ROOT/folder).rglob('*.py')
    if not any(part.endswith('_tests') or part=='tests' for part in p.parts)
    and not p.name.startswith('test_')}))


@dataclass(frozen=True)
class CampaignConfig:
    observation_seconds: int = 120
    max_pairs: int = 3
    virtual_quote: str = '3000'
    per_pair_quote: str = '1000'
    maker_fee_rate: str = '0.0004'
    freshness_ms: int = 5000
    decision_delay_ms: int = 80
    reorder_ms: int = 1000
    queue_multiplier: int = 1
    policy: str = 'U1'
    paper_trial_authorized: bool = False
    selector: dict = None
    max_session_records: int = 200000
    max_capture_mib: int = 256
    max_drawdown_fraction: str = '0.10'

    def __post_init__(self):
        for name in ('observation_seconds','max_pairs','freshness_ms','max_session_records','max_capture_mib'):
            if type(getattr(self,name)) is not int or getattr(self,name)<1:raise ValueError('positive campaign limits required')
        if not 1<=self.max_pairs<=10 or type(self.decision_delay_ms) is not int or self.decision_delay_ms<0:
            raise ValueError('invalid pair count/decision latency')
        if type(self.reorder_ms) is not int or not 0<=self.reorder_ms<=10000:raise ValueError('invalid reorder budget')
        if type(self.queue_multiplier) is not int or not 1<=self.queue_multiplier<=10:raise ValueError('invalid queue sensitivity')
        if self.policy not in ('U1','H1','TRADITIONAL','U2','G2') or type(self.paper_trial_authorized) is not bool:
            raise ValueError('explicit strategy and Paper-only authorization required')
        for name in ('virtual_quote','per_pair_quote','maker_fee_rate','max_drawdown_fraction'):
            if type(getattr(self,name)) is not str or not D(getattr(self,name)).is_finite():raise ValueError('exact finite amounts required')
        if min(D(self.virtual_quote),D(self.per_pair_quote))<=0 or not -D('.01')<D(self.maker_fee_rate)<D('.01'):
            raise ValueError('invalid virtual funds or conservative fee')
        if not 0<D(self.max_drawdown_fraction)<1:raise ValueError('drawdown fraction must be in (0,1)')
        from pair_selection.selector_files.pair_selector import SelectorConfig
        if type(self.selector) is not dict:raise ValueError('explicit HL SelectorConfig required; no MEXC defaults')
        SelectorConfig(**self.selector)

    def payload(self):return asdict(self)


def paper_risk_config(config,budget):
    veto,hard,degrade=A.VETO_NEW_ORDERS,A.HARD_STOP,A.DEGRADE
    def limit(value,action):return LimitConfig(True,U.VETO_NEW_ORDERS,action,value)
    stale=config.freshness_ms
    inventory_cap=D('.95')/(1+max(D(0),-D(config.maker_fee_rate)))
    return RiskConfig(
        InventoryMaxConfig(True,U.VETO_NEW_ORDERS,degrade,budget*inventory_cap,inventory_cap),
        limit(D(0),degrade),limit(budget/D(5),degrade),limit(40,veto),limit(budget,degrade),
        RejectBurstConfig(True,U.VETO_NEW_ORDERS,veto,60000,20),limit(30000,veto),limit(30000,veto),
        limit(budget*D(config.max_drawdown_fraction),hard),limit(budget*D(config.max_drawdown_fraction),hard),
        RuleConfig(True,U.VETO_NEW_ORDERS,hard),RuleConfig(True,U.VETO_NEW_ORDERS,veto),
        StaleConfig(True,U.VETO_NEW_ORDERS,veto,stale,stale*2),
        StaleConfig(True,U.VETO_NEW_ORDERS,veto,stale,stale*2),
        StaleConfig(True,U.VETO_NEW_ORDERS,veto,stale,None),
        StaleConfig(True,U.RECORD_ONLY,U.RECORD_ONLY,stale,None),
        RuleConfig(True,U.VETO_NEW_ORDERS,veto),RuleConfig(True,U.VETO_NEW_ORDERS,veto),
        RuleConfig(True,U.VETO_NEW_ORDERS,hard),RuleConfig(True,U.VETO_NEW_ORDERS,veto),
        limit(D(2000),veto),limit(D(2000),veto),60000)


def resolve_paper_trial(instrument,config,profile,receipt,known_at_wall_ms,*,data_origin='HYPERLIQUID_PUBLIC_MAINNET_MARKET_DATA'):
    """Metadata alone grants nothing; require code qualification and native selection.

    A named ONE-SHOT native registry trial, not a production-qualified capability.
    Receipt is trusted local release evidence, not a cryptographic attestation.
    """
    if not config.paper_trial_authorized:return dict(status='REFUSED',reasons=['PAPER_TRIAL_NOT_AUTHORIZED'])
    if not profile.get('eligible') or not profile.get('rankable'):
        return dict(status='REFUSED',reasons=['SELECTOR_NOT_QUALIFIED'])
    expected=source_manifest(ROOT,QUALIFICATION_SOURCES)['sha256']
    if type(receipt) is not dict or receipt.get('status')!='OFFLINE_QUALIFIED' or receipt.get('source_manifest_sha256')!=expected:
        return dict(status='REFUSED',reasons=['CODE_QUALIFICATION_RECEIPT_MISSING_OR_STALE'])
    scope={'SYNTHETIC_TEST_ONLY':'SYNTHETIC_FIXTURE_ONLY',
           'HYPERLIQUID_PUBLIC_MAINNET_MARKET_DATA':'PUBLIC_DATA_LOCAL_PAPER_TRIAL_ONLY'}.get(data_origin)
    if (scope is None or receipt.get('scope')!=scope or instrument.network!='mainnet'
            or receipt.get('network')!='mainnet' or type(receipt.get('policies')) is not list
            or config.policy not in receipt['policies']):
        return dict(status='REFUSED',reasons=['QUALIFICATION_SCOPE_NETWORK_OR_POLICY_DIFFERS'])
    if receipt.get('profile_sha256')!=canonical_sha256(dict(selector=config.selector,freshness_ms=config.freshness_ms)):
        return dict(status='REFUSED',reasons=['OBSERVATION_SELECTOR_PROFILE_NOT_QUALIFIED'])
    if data_origin=='HYPERLIQUID_PUBLIC_MAINNET_MARKET_DATA':
        from orchestration.hyperliquid_qualification import verify_public_receipt
        verified=verify_public_receipt(receipt,config,known_at_wall_ms,root=ROOT,source_sha256=expected)
        if verified['status']!='PASS':return verified
        if profile.get('status')!='PAPER_ECONOMIC_SCENARIO_QUALIFIED':
            return dict(status='REFUSED',reasons=['PUBLIC_V2_RECEIPT_REQUIRES_V2_SCENARIO_SELECTION'])
    caps={c:dict(state='NOT_QUALIFIED',reason='NOT_PRODUCTION_QUALIFIED') for c in CAPABILITIES}
    for c in ('PAPER_FIXTURE','CAUSAL_SHADOW'):
        caps[c]=dict(state='QUALIFIED',scope='BOUNDED_LOCAL_SIMULATION_ONLY',evidence=['offline qualification receipt',
            'current receive-causal selection window'],source_manifest_sha256=expected)
    entry=dict(instrument=instrument.payload(),status='EXPERIMENTAL_PAPER_ONLY',capabilities=caps,
               plan_profile='HL_U1_PILOT_EXPLICIT_NOT_MEXC',valid_until_utc=None,revoked=None)
    registry=InstrumentRegistry(dict(schema='STARK_INSTRUMENT_REGISTRY_V1',registry_id='HL_PAPER_PILOT_V1',
        code_sources=list(QUALIFICATION_SOURCES),entries=[entry]),repo_root=ROOT,instrument_type=HyperliquidSpotInstrument)
    trial=dict(trial_id='hl-paper-'+instrument.coin,instrument=instrument.coin,capability='PUBLIC_PAPER',
        max_launches=1,operator='EXPLICIT_CAMPAIGN_CONFIGURATION',reason='USER_AUTHORIZED_PUBLIC_LOCAL_PAPER_ONLY')
    now=datetime.fromtimestamp(known_at_wall_ms/1000,timezone.utc).isoformat()
    return registry.resolve(instrument.coin,'PAPER',now_utc=now,trial=trial,trials_used=0)
