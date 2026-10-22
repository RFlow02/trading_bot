"""V2-based U1 scenario qualification, separate from native Research Shadow.

Geometry minus costs is conditional feasibility for a bounded Paper experiment,
not expected returns, fill probability or an empirical trading edge. V1 scores
never rank this shortlist. Only rebuilt evidence enters this public boundary.
"""
from decimal import Decimal as D
from research.research_files.hyperliquid_v2_evidence import build_campaign
from common.research_encoding import digest
from common.source_clock import source_contract,RECEIPT_CAUSAL_CAPTURE
from quote_engine.quote_files.u1_faithful import closed_anchor
from oms.oms_files.hyperliquid_order_terms import canonical_price,canonical_size
from research.research_files.hyperliquid_v2_plan import ResearchLimits


def qualification_profile(plan):
    """Named semantic profile, independent of resource budgets and asset claims.

    A changed Research geometry/freshness, cost scenario or U1 fee needs a new
    code-qualification receipt; a frozen plan alone is not release qualification.
    """
    limits=ResearchLimits(**plan['research_limits']);cfg=plan['paper_config']
    result=dict(schema='STARK_HL_V2_QUALIFICATION_PROFILE_V1',research=dict(
        freshness_ms=list(limits.freshness),sample_ms=limits.sample_ms,depth_band_bps=limits.depth_band_bps),
        economic_policy=plan['economic_policy'],selector=cfg['selector'],paper_freshness_ms=cfg['freshness_ms'],
        maker_fee_rate=cfg['maker_fee_rate'],strategy=dict(name=cfg['policy'],levels=10,spacing_pct=1.))
    from research.research_files.hyperliquid_observation_profile import data_profile,OBSERVATION_PROFILE,profile_contract
    if data_profile(plan)==OBSERVATION_PROFILE:result['data_contract']=profile_contract(plan)
    if 'temporal_config' in plan:
        from common.temporal_config import TemporalConfig
        result['temporal_contract']=TemporalConfig.from_payload(plan['temporal_config']).payload()
    if source_contract(plan)==RECEIPT_CAUSAL_CAPTURE:result['source_time_contract']=RECEIPT_CAUSAL_CAPTURE
    return result


def _economics(rows,shadow,plan,instrument,*,allocated_budget=None):
    policy=plan['economic_policy'];cells=[r for side in shadow['dimensions']['statistical_sufficiency']['by_side_and_horizon'].values() for r in side.values()]
    downside=max(max(0,-r['block_median_interval']['lower']) for r in cells)
    regimes=[r['median_bps'] for cell in cells for r in cell['regimes'].values()]
    # 1-Kish/B is occupancy concentration, NOT a validated effective independent N.
    concentration=max(1-r['kish_block_occupancy']/r['populated_blocks'] for r in cells)
    if concentration>policy['max_kish_concentration']:raise ValueError('BLOCK_OCCUPANCY_CONCENTRATION')
    if any(r is None or r<policy['minimum_regime_median_bps'] for r in regimes):raise ValueError('REGIME_DOWNSIDE')
    anchor=closed_anchor(rows[-1]['candles'],rows[-1]['known_at_wall_ms'])
    if anchor is None:raise ValueError('U1_CLOSED_ANCHOR_UNAVAILABLE')
    a=D(str(anchor.value));spacing=D(str(anchor.spacing_reference))/100
    bid=canonical_price(a-spacing,'BID',instrument['sz_decimals'])
    ask=canonical_price(a+spacing,'ASK',instrument['sz_decimals'])
    budget=D(plan['paper_config']['per_pair_quote']) if allocated_budget is None else allocated_budget
    fee=D(plan['paper_config']['maker_fee_rate'])
    if bid is None or ask is None or bid<=0 or ask<=bid:raise ValueError('U1_GRID_INVALID')
    # All ten initial buy slots must be funded after lot rounding; no credit for unowned base.
    for level in range(1,11):
        price=canonical_price(a-level*spacing,'BID',instrument['sz_decimals'])
        if price is None or price<=0:raise ValueError('U1_TEN_BANDS_INVALID')
        size=canonical_size(budget/(1+max(D(0),fee))/10/price,instrument['sz_decimals'])
        if size<=0 or size*price<10:raise ValueError('U1_LOT_MIN_NOTIONAL_NOT_FUNDED')
    gross=float((ask-bid)/bid*10000)
    cost=sum(policy[k] for k in ('roundtrip_fee_bps','unwind_budget_bps','latency_budget_bps'))+downside
    margin=gross-cost
    if margin<policy['minimum_margin_bps']:raise ValueError('U1_CONDITIONAL_COST_MARGIN')
    return dict(scenario='CLOSED_U1_NEAREST_BAND_ROUNDTRIP_NOT_A_FILL_OR_EDGE_ESTIMATE',
        gross_geometry_bps=gross,cost_budget_bps=cost,downside_block_interval_bps=downside,
        conservative_margin_bps=margin,worst_regime_median_bps=min(regimes),occupancy_concentration=concentration,
        economic_edge='NOT_DEMONSTRATED',queue_position='UNIDENTIFIED',fill_probability='UNIDENTIFIED')


def select_verified(root,plan):
    evidence=build_campaign(root,plan);results=[]
    for instrument in plan['instruments']:
        coin=instrument['coin'];shadow=evidence['shadow'][coin];rows=evidence['windows'][coin]
        result=dict(symbol=coin,instrument=instrument,status='RESEARCH_ONLY',eligible=False,rankable=False,
            shadow_state=shadow['state'],shadow_sha256=digest(shadow),reasons=[])
        if source_contract(plan)==RECEIPT_CAUSAL_CAPTURE:
            result['reasons'].append('SOURCE_TIME_CAPTURE_REQUIRES_SEPARATE_PAPER_QUALIFICATION')
        elif 'temporal_config' in plan:
            result['reasons'].append('TEMPORAL_PROFILE_REQUIRES_SEPARATE_QUALIFICATION')
            result['temporal_shadow_sha256']=digest(evidence['temporal_shadow'][coin])
        elif shadow['state']!='RESEARCH_CANDIDATE':result['reasons'].append('V2_NOT_RESEARCH_CANDIDATE')
        elif plan['purpose'] not in ('VALIDATION','SYNTHETIC_TEST_ONLY'):result['reasons'].append('EXPLORATORY_NOT_PROMOTABLE')
        else:
            try:
                economics=_economics(rows,shadow,plan,instrument)
                result.update(status='PAPER_ECONOMIC_SCENARIO_QUALIFIED',eligible=True,rankable=True,economics=economics,
                    coverage=min(w['channel']['simultaneous_coverage_lower_bound'] for w in rows))
            except (ValueError,KeyError,TypeError,ArithmeticError) as error:result['reasons'].append(str(error))
        from research.research_files.hyperliquid_funnel import exclusion_reasons
        result['reasons']=sorted(set(result['reasons']+exclusion_reasons(rows,shadow)))
        results.append(result)
    admitted=sorted((r for r in results if r['eligible']),key=lambda r:(
        -r['economics']['conservative_margin_bps'],-r['economics']['worst_regime_median_bps'],
        r['economics']['occupancy_concentration'],-r['coverage'],r['instrument']['base_token_id'],r['instrument']['pair_index']))
    selection=dict(schema='STARK_HL_V2_BASED_SELECTION_V1',engine='FULL_HL_RESEARCH_V2',
        plan_sha256=evidence['plan_sha256'],evidence_sha256=digest(evidence),source_manifest=evidence['source_manifest'],
        origin=plan['purpose'],selection=results,ranking=[r['symbol'] for r in admitted],
        known_at_wall_ms=max(w['end_wall_ms'] for w in plan['windows']),
        maximum_age_ms=plan['economic_policy']['maximum_age_ms'],
        shadow_operational_use=False,authorization='REQUIRES_REGISTRY_PORTFOLIO_RISK_OMS',
        v1_fallback=False,ranking_rule='MARGIN_REGIME_CONCENTRATION_COVERAGE_TOKEN_ID_PAIR_INDEX_V1')
    return evidence,selection
