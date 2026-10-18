"""Offline adversarial qualification and fresh-process fixture resource measurements.

Synthetic scenarios falsify software contracts; they do not validate predictions,
live freshness, queue fills or economics. No acquisition APIs are invoked.
"""
import argparse
import asyncio
import contextlib
import io
import json
from pathlib import Path
import statistics
import subprocess
import sys
import time
import unittest
from unittest.mock import patch

from market_data.market_files.attempt_telemetry import process_memory
from research.research_files.research_recording import encoded, digest


class NullRecorder:
    def __init__(self,*args,**kwargs): pass
    async def start(self): pass
    def start_stream(self,*args): return 1
    def record_ticker(self,*args): pass
    def record_trade(self,*args): pass
    def record_book(self,*args): pass
    def stop_stream(self,*args): pass
    async def finish(self,*args): return dict(status='OFF')


class NullCapabilities:
    rows = ()
    def __init__(self,*args,**kwargs): pass
    def capture(self,*args): pass
    def summary(self): return dict(status='OFF',checkpoints=[])


async def worker(mode, directory):
    from research import research_v2_fixture as fixture
    directory.mkdir(parents=True,exist_ok=False)
    with contextlib.ExitStack() as stack:
        # The event loop has already created its local Windows wake-up socket.
        stack.enter_context(patch('socket.socket.connect',side_effect=AssertionError('offline only')))
        stack.enter_context(patch('socket.getaddrinfo',side_effect=AssertionError('offline only')))
        if mode != 'RECORD': stack.enter_context(patch.object(fixture,'ResearchRecording',NullRecorder))
        if mode == 'NATIVE': stack.enter_context(patch.object(fixture,'CapabilityObservation',NullCapabilities))
        cpu_start,wall_start = time.process_time(),time.perf_counter()
        report = await fixture.record_fixture(directory/'recording',verify_native=False)
        cpu,wall = time.process_time()-cpu_start,time.perf_counter()-wall_start
    native = {s:{k:v for k,v in data.items() if k in
                 ('observation_buffer','markout_samples','post_fill_move_samples')}
              for s,data in report['targeted_research']['sample_evidence'].items()}
    result = dict(mode=mode,cpu_seconds=cpu,wall_seconds=wall,memory=process_memory(),
                  native_evidence_sha256=digest(native),
                  recording_bytes=sum(p.stat().st_size for p in (directory/'recording').glob('*') if p.is_file()),
                  recorder_status=report['research_recording']['status'],
                  scope='SYNTHETIC_48_CALLBACK_STEPS_250MS_VIRTUAL; WRITER_PACED_1MS_NOT_LIVE')
    if mode == 'RECORD':
        from research.research_files.research_evidence import build
        start = time.process_time()
        evidence = build(directory/'recording',acquisition=report)
        result.update(builder_cpu_seconds=time.process_time()-start,
                      builder_output_bytes=len(encoded(evidence)),
                      observed_reconciliation=evidence['observed_reconciliation'],
                      schedule_counts={k:len(v[0]['samples']) for k,v in evidence['schedules'].items()})
        (directory/'builder.json').write_bytes(encoded(evidence))
    (directory/'worker.json').write_bytes(encoded(result))
    return result


def adversarial_matrix():
    b = 'research.research_tests.test_research_v2_bootstrap.BootstrapTests.'
    r = 'research.research_tests.test_research_v2_readiness.'
    e = 'research.research_tests.test_research_v2_evidence.EvidenceTests.'
    s = 'research.research_tests.test_research_v2_selector.'
    definitions = [
        ('01','High spread, unusable depth',s+'AdversarialPropertyTests.test_high_spread_tiny_depth_violates_native_gate','depth property','execution queue unknown'),
        ('02','Liquid market, competitive spread',s+'AdversarialPropertyTests.test_liquid_competitive_spread_violates_native_gate','spread property','net economics unknown'),
        ('03','Static ACTIVE book',r+'CapabilityTests.test_active_is_not_fresh_and_future_missing_or_nonfinite_clocks_fail','depth expires','unchanged book not certified'),
        ('04','Disconnected feed',r+'CapabilityTests.test_no_status_no_lineage_or_disconnect_cannot_grant_book_ready','no book capability','no carry-forward permitted'),
        ('05','Slow correct bootstrap',b+'test_first_delta_seed_preserves_two_push_validation_and_original_delay','native two-push readiness','live latency unmeasured'),
        ('06','Incompatible seed / REST fault',b+'test_rest_failure_or_incompatible_seed_never_recovers_silently','FAIL_STOP','no retry qualified'),
        ('07','No trade in warm-up',r+'ObserverTests.test_no_trade_research_collects_quotes_without_native_profile_or_proxy','quote capability only','fill and markout unavailable'),
        ('08','Trades with insufficient proxy evidence',s+'AdversarialPropertyTests.test_few_fill_proxies_are_insufficient_not_a_market_violation','statistical insufficiency','economics unidentified'),
        ('09','Many dependent positive markouts',s+'StatisticalTests.test_many_correlated_positive_proxies_are_not_independent_observations','240 proxies, 3 blocks','effective independent N unknown'),
        ('10','Favorable future information',e+'test_future_mutations_cannot_change_earlier_reconstructed_states','unchanged causal prefix','future horizon only known later'),
        ('11','Strong adverse selection',s+'AdversarialPropertyTests.test_strong_adverse_selection_is_visible_without_net_profit_inference','negative ratio one','net P&L unidentified'),
        ('12','Good spread, unknown unwind',s+'AdversarialPropertyTests.test_unknown_unwind_fees_and_execution_cannot_become_profit_claim','explicit unknown execution/unwind','unwind cost not measurable here'),
        ('13','Only one favorable regime',s+'ContractTests.test_negative_markouts_and_regime_heterogeneity_remain_visible_without_profit_claims','per-regime medians retained','regime forecasts unidentified'),
        ('14','Misclassified stock token',s+'ContractTests.test_instrument_is_never_classified_by_ticker_name_and_stock_tag_has_precedence','stock excluded, ambiguity unknown','venue tags can be wrong'),
        ('15','Selective missing observations',s+'StatisticalTests.test_unknown_dependence_or_missingness_is_not_assessable_and_no_imputation','not assessable, no imputation','MNAR cannot be disproved'),
        ('16','Duplicated snapshots and trades',e+'test_duplicate_snapshots_or_trades_do_not_inflate_information','same distinct evidence','duration is not information N'),
        ('17','Torn / incompatible recorder digest',e+'test_hash_tampering_truncation_and_open_manifest_are_rejected','UNAVAILABLE','no partial promotion'),
        ('18','Ranking sensitivity',s+'ContractTests.test_ranking_sensitivity_is_reported_without_changing_native_ranks','small perturbation, rank displacement','no economic ranking guarantee'),
        ('19','Invalid design or unqualified assumption at terminal budget',s+'ContractTests.test_only_an_observational_shortfall_at_terminal_budget_is_budget_exhausted','CAMPAIGN_INVALID / NOT_ASSESSABLE, never BUDGET_EXHAUSTED','none'),
        ('20','Reason classes mixed into one state',s+'ReviewTaxonomyTests.test_reason_classes_are_disjoint_and_map_to_distinct_states','one class per state','none'),
        ('21','Failed or clockless window',s+'ReviewTaxonomyTests.test_failed_or_clockless_windows_are_classified_not_crashed','classified, no crash','none'),
        ('22','Declared independence contradicted by the data',s+'ReviewTaxonomyTests.test_declared_independence_contradicted_by_positive_lag_one_is_not_a_candidate','NOT_ASSESSABLE','passing the test does not prove independence'),
        ('23','Windows scored under different V1 configurations',s+'ReviewTaxonomyTests.test_windows_scored_under_different_selector_configurations_are_an_invalid_campaign','CAMPAIGN_INVALID','none'),
        ('24','Candidate resting on vacuous property gates',s+'ReviewTaxonomyTests.test_a_candidate_cannot_rest_on_vacuous_property_gates','NOT_ASSESSABLE','gate thresholds are not calibrated here'),
        ('25','Window-end censoring counted as missingness',s+'ReviewTaxonomyTests.test_window_end_censoring_is_not_missing_outcome','censored, not missing','MNAR cannot be disproved'),
        ('26','Torn compressed recording relinked to valid digests',e+'test_relinked_torn_compressed_stream_is_rejected','UNAVAILABLE','no partial promotion'),
        ('27','Regime levels mistaken for serial dependence',s+'ReviewTaxonomyTests.test_lag_one_falsification_pairs_only_adjacent_blocks_of_the_same_window','within-window adjacent pairs only','weak dependence in short windows'),
    ]
    rows = []
    for ident,title,test,known,unknown in definitions:
        log = io.StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromName(test)
        result = unittest.TextTestRunner(stream=log,verbosity=1).run(suite)
        success = result.wasSuccessful() and result.testsRun>0 and not result.skipped
        rows.append(dict(id=ident,scenario=title,known_property=known,expected='CONTRACT_ASSERTIONS_HOLD',
                         observed='DETECTED_AS_SPECIFIED' if success else 'ERROR',component=test,
                         non_identifiable=unknown,error=None if success else log.getvalue(),
                         severity_if_missed='HIGH',software_test=True,statistical_or_economic_validation=False))
    return rows


def qualify(output):
    output.mkdir(parents=True,exist_ok=False)
    rows = adversarial_matrix()
    workers = []
    for repeat in range(3):
        for mode in ('NATIVE','CAPABILITIES','RECORD'):
            directory = output/(str(repeat)+'_'+mode)
            run = subprocess.run([sys.executable,'-B','-s','-m','research.qualify_research_v2',
                                  '--worker',mode,'--output',str(directory)],capture_output=True,text=True)
            (output/(directory.name+'.log')).write_text(run.stdout+run.stderr,encoding='utf-8')
            if run.returncode: raise RuntimeError('worker failed: '+directory.name)
            workers.append(json.loads((directory/'worker.json').read_bytes()))
    if len({w['native_evidence_sha256'] for w in workers}) != 1:
        raise ValueError('native evidence differs across instrumentation modes')
    result = dict(schema='STARK_RESEARCH_V2_QUALIFICATION_V1',adversarial=rows,workers=workers,
                  native_evidence_identical=True,
                  cpu_median_seconds={mode:statistics.median(w['cpu_seconds'] for w in workers if w['mode']==mode)
                                      for mode in ('NATIVE','CAPABILITIES','RECORD')},
                  resources_scope='FRESH_PROCESSES; SYNTHETIC_PACED_WORKLOAD; NOT_LIVE_PERFORMANCE',
                  live_acquisitions=0,orders=0,paper_executions=0,
                  verdict='PASS' if all(r['error'] is None for r in rows) else 'FAIL')
    (output/'qualification.json').write_bytes(encoded(result))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--worker',choices=('NATIVE','CAPABILITIES','RECORD'))
    args = parser.parse_args(argv)
    result = asyncio.run(worker(args.worker,args.output)) if args.worker else qualify(args.output.resolve())
    print(json.dumps({k:result[k] for k in ('verdict','native_evidence_identical','cpu_median_seconds') if k in result}))
    return 1 if result.get('verdict')=='FAIL' else 0


if __name__ == '__main__':
    raise SystemExit(main())
