"""Explicit FWD-L profile. Only the five mandate-authorized Risk leaves may differ."""
from dataclasses import replace
import hashlib
import json
from pathlib import Path

from recovery.recovery_files import state_codec as codec
from research.ER05_C_ETH_STATEFUL_REPLAY.replay import risk_config
from risk.risk_files.risk_models import UnavailablePolicy

PROFILE = 'FWD_L_SAFETY_V1'
# FWD_L_SAFETY_V2 = V1 + long-run storage (approved): checkpoint v4 with execution
# diagnostics V3. Risk, economics, timing, Health, G3 and every other owner input
# are V1's, checked by the same code. V1 itself is frozen and validated unchanged.
PROFILE_V2 = 'FWD_L_SAFETY_V2'
STORAGE = {PROFILE: (('checkpoint_version', 3),),
           PROFILE_V2: (('checkpoint_version', 4), ('execution_diagnostics', 'V3'))}
HEALTH_RULES = ('stream_failure', 'reconciliation_mismatch', 'exchange_clock_anomaly')
PARENT_SHA256 = 'f84c827d79bb8ab133cede5a47fb52e20cb754eb319a9bdcb31fbd8d860c625a'
PARENT = Path(__file__).resolve().parents[1]/'ER05_E3B4_ECONOMIC_DIAGNOSTICS/PROTOCOL.json'


def fwd_timing(trial, declaration):
    """Reserve one cadence for arming before the 1800 scheduled openings.

    The native absolute cutoff is still strict. Arming slower than this finite
    allowance can reduce the achieved count; it never extends itself at runtime.
    The existing max_trial_cycles forecast must still cover final opening/drain.
    """
    reserve=trial['cadence_ms']
    updated=dict(trial,opening_deadline_ms=trial['opening_deadline_ms']+reserve)
    return updated,dict(declaration,version='FWD_L_TIMING_V1',arming_reserve_ms=reserve,
                        opening_deadline_ms=updated['opening_deadline_ms'])


def profile_config(*, pending_new_ms, cancel_pending_ms):
    base = risk_config()
    for name, value in (('pending_new_timeout',pending_new_ms),('cancel_pending_timeout',cancel_pending_ms)):
        if type(value) is not int or value < getattr(base,name).limit:
            raise ValueError('FWD deadline must be a derived integer at least the B3 limit')
    # Timed Recovery admits only independently verified pending CANCELs under
    # native VETO/NORMAL, with CANCEL-only routing and a valid native deadline.
    # All other non-OK reconciliation causes remain terminal at preflight.
    # B3 itself uses RECORD_ONLY: this is still a fifth canonical B3 difference.
    changes = {name:replace(getattr(base,name),unavailable_policy=(UnavailablePolicy.VETO_NEW_ORDERS
               if name == 'reconciliation_mismatch' else UnavailablePolicy.HARD_STOP)) for name in HEALTH_RULES}
    return replace(base, **changes,
        pending_new_timeout=replace(base.pending_new_timeout,limit=pending_new_ms),
        cancel_pending_timeout=replace(base.cancel_pending_timeout,limit=cancel_pending_ms))


def canonical_diff(original, observed, prefix=''):
    if type(original) is dict and type(observed) is dict:
        result=[]
        for key in sorted(original.keys()|observed.keys()):
            path=prefix+'.'+key if prefix else key
            if key not in original or key not in observed:
                result.append(dict(path=path,before=original[key] if key in original else {'missing':True},
                                   after=observed[key] if key in observed else {'missing':True}))
            else:result.extend(canonical_diff(original[key],observed[key],path))
        return result
    return [] if type(original) is type(observed) and original == observed else [dict(path=prefix,before=original,after=observed)]


def validate_profile(plan):
    values, timing = plan['owner_inputs'], plan['trial']
    profile = values.get('safety_profile')
    if type(profile) is not str or profile not in STORAGE:
        raise ValueError('unknown explicit FWD safety profile')
    raw=PARENT.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=PARENT_SHA256:
        raise ValueError('frozen E3B-4 protocol hash differs')
    frozen=json.loads(raw)
    expected=codec.config_payload(profile_config(pending_new_ms=timing['pending_new_timeout_ms'],
                                                cancel_pending_ms=timing['cancel_pending_timeout_ms']))
    # Type-sensitive canonical equality also rejects bool-as-int and hidden fields.
    if canonical_diff(expected,plan['risk_config']):
        raise ValueError('unauthorized FWD Risk deviation')
    for key, expected_value in (
        ('quote_config',frozen['policy']['quote']),('inventory_config',frozen['policy']['inventory']),
        ('base_quantity',frozen['policy']['capital']['base']),('quote_quantity',frozen['policy']['capital']['quote']),
        ('fee_schedule',{k:frozen['fee_scenarios']['F0000'][k] for k in ('maker_rate','taker_rate')}),
        ('place_arrival_policy',frozen['policy']['place_arrival_policy']),
        ('latency_config',dict(place_arrival_ms=150,place_ack_ms=150,cancel_arrival_ms=150,cancel_effective_ms=200)),
        *STORAGE[profile],('incremental_recovery',True)):
        if canonical_diff(expected_value,values.get(key)):
            raise ValueError('frozen FWD owner configuration differs: '+key)
    for key,value in dict(cadence_ms=1000,routing_budget_ms=65,feedback_budget_ms=120,loop_guard_ms=250,
                          publication_delay_ms=1000).items():
        if type(timing.get(key)) is not int or timing[key]!=value:
            raise ValueError('frozen FWD timing differs: '+key)
    # Bind the allowed limits to the declared full-horizon derivation. Merely
    # matching trial and Risk numbers would otherwise permit arbitrary larger
    # timeouts. This is plan metadata, not a new execution-evidence schema.
    declaration=values.get('fwd_timing_declaration')
    if type(declaration) is not dict or type(declaration.get('assumptions')) is not dict:
        raise ValueError('explicit FWD timing derivation required')
    shape=declaration['assumptions']
    for key,clock_key in (('quantization_ms','quantization_ms'),('server_event_skew_ms','server_event_skew_ms'),
                          ('drift_ppm','drift_ppm'),('local_drift_ppm','local_drift_ppm'),
                          ('wall_monotonic_tolerance_ns','wall_tolerance_ns')):
        if canonical_diff(shape.get(key),plan['clock'].get(clock_key)):
            raise ValueError('FWD forecast shape differs from acquisition declaration')
    from research.ER05_FWD01_LIVE_PAPER_VALIDATION.plan import build_plan as derive
    instrument,execution=values['instrument_constraints'],values['execution_constraints']
    metadata=dict(precision=dict(price=instrument['tick_size'],amount=execution['amount_step']),
        limits=dict(cost=dict(min=instrument['minimum_order_notional']),amount=dict(min=execution['minimum_amount'])))
    derived,derived_declaration=derive(dict(supervised_diagnostics=dict(local_discipline_declaration=shape)),
                                     metadata,duration_s=timing['opening_cycles'])
    derived_trial,derived_declaration=fwd_timing(derived['trial'],derived_declaration)
    if canonical_diff(derived_trial,timing) or canonical_diff(derived_declaration,declaration):
        raise ValueError('FWD timing differs from full-horizon derivation')
    return canonical_diff(codec.config_payload(risk_config()),plan['risk_config'])
