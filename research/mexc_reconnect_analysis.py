"""Frozen long-run and reconnect verdicts over trial-level evidence."""
from collections import Counter

from research.mexc_book_coverage_fidelity import KINDS,LABELS
from research.mexc_reconnect_lifecycle import NATIVE_COLUMNS,STRUCTURE_COLUMNS


def checkpoint_bad(row,near_only=False):
    if not row['comparison']['aligned']: return False
    return any(side['unexplained_near_touch'][kind] if near_only else side['counts']['UNEXPLAINED'][kind]
               for side in row['comparison']['sides'].values() for kind in ('WS_ONLY','REST_ONLY','MATERIAL_QUANTITY_MISMATCH'))


def summarize_trial(trial,config):
    frames=[dict(zip(NATIVE_COLUMNS,row)) for row in trial['native_frames']]
    structures=[dict(zip(STRUCTURE_COLUMNS,row)) for row in trial['structural_rows']]
    counts=Counter(row['classification'] for row in frames)
    checkpoints=trial['checkpoints']
    first_fault=min((row['requested_monotonic_ns'] for row in trial['outages']),default=float('inf'))
    before=[row for row in checkpoints if row['request_started_monotonic_ns']<first_fault and row['comparison']['aligned']]
    after=[row for row in checkpoints if row['request_started_monotonic_ns']>=first_fault and row['comparison']['aligned']]
    pre_structure=[row for row in structures if row['monotonic_ns']<first_fault]
    bad_pre_structure=any(not row['valid'] or row['rollback'] or row['duplicate_application'] or not row['tail_matches'] for row in pre_structure)
    repeated_pre=sum(checkpoint_bad(row) for row in before)>=config['repeated_error_checkpoint_minimum']
    pre_near=any(checkpoint_bad(row,True) for row in before)
    pre_clean=bool(before and not bad_pre_structure and not repeated_pre and not pre_near and not any(checkpoint_bad(row) for row in before))
    post_error=any(checkpoint_bad(row) for row in after)
    gaps=[row for row in frames if row['classification']=='GAP']
    cross=[row for row in structures if row['crossed']]
    structural_bad=any(not row['valid'] or row['rollback'] or row['duplicate_application'] or not row['tail_matches'] for row in structures)
    silent_replacements=sum(row['authoritative_seed_count']==0 for row in trial['book_lineages'])
    unexpected_ack_keys=sorted({key for row in trial['acks'] for key in row['unexpected_keys']})
    reseeds=sum(outage.get('reseed_observed',False) for outage in trial['outages'])
    no_reseed=sum(outage.get('checkpoint_label')=='FIRST_POST_RECONNECT_PUSH' for outage in trial['outages'])
    stale=sum(example.get('stale_survival_candidate',False) or example.get('missed_quantity_update_candidate',False)
              for row in checkpoints for example in row.get('stale_provenance_examples',[]))
    appeared=sum(example.get('blackout_appearance_candidate',False) for row in checkpoints for example in row.get('stale_provenance_examples',[]))
    groups={}
    for phase in ('PRE_OUTAGE_1','POST_OUTAGE_1','PRE_OUTAGE_2','POST_OUTAGE_2','LONG_RUN_NORMAL'):
        selected=[row for row in checkpoints if row['phase']==phase]
        groups[phase]=dict(checkpoints=len(selected),aligned=sum(row['comparison']['aligned'] for row in selected),
            unaligned=sum(not row['comparison']['aligned'] for row in selected),
            near_touch_unexplained={kind:sum(side['unexplained_near_touch'][kind] for row in selected for side in row['comparison']['sides'].values()) for kind in KINDS},
            counts={label:{kind:sum(side['counts'][label][kind] for row in selected for side in row['comparison']['sides'].values()) for kind in KINDS} for label in LABELS})
    comparable=[row for row in checkpoints if row['comparison']['aligned'] and row['comparison']['near_touch_fully_comparable']]
    successful_outages=[row for row in trial['outages'] if row.get('watcher_exception') and row.get('first_post_state') and row.get('first_native_push') and row.get('new_client_object_id')!=row['client_object_id']]
    required=len(config['outages'])
    phases_ok=all(any(row['phase']==phase for row in comparable) for phase in ('PRE_OUTAGE_1',)+tuple(f'POST_OUTAGE_{n}' for n in range(1,required+1)))
    normal_count=sum(row['phase']=='LONG_RUN_NORMAL' for row in comparable)
    interpretable=bool(trial['error'] is None and trial['core_seconds'] is not None and trial['core_seconds']>=config['trial_duration_seconds']-.5 and
        len(trial['outages'])==required and len(successful_outages)==required and phases_ok and normal_count>=2)
    near_error=any(checkpoint_bad(row,True) for row in checkpoints)
    repeats=sum(checkpoint_bad(row) for row in checkpoints)>=config['repeated_error_checkpoint_minimum']
    reseed_correct=all(seed['first_applied'] is None or seed['first_applied']['resulting_nonce']==seed['first_applied']['to_version'] for seed in trial['seeds'])
    pass_natural=bool(interpretable and set(counts)<= {'FIRST_OBSERVATION','CONTIGUOUS'} and not structural_bad and not near_error and not repeats and not stale and reseed_correct and not silent_replacements)
    arm_b_clean=bool(pass_natural and reseeds==required and len(trial['book_lineages'])>=required+1)
    reconnect_defect=bool(pre_clean and post_error and (gaps or stale or structural_bad or no_reseed))
    longrun_defect=bool(bad_pre_structure or repeated_pre or pre_near)
    trigger_b=bool(gaps or stale or repeats or (no_reseed and post_error) or reconnect_defect or silent_replacements or trial['error'])
    intervals=[]; active=None
    for row in structures:
        if active is not None and (row['book_lineage']!=active['book_lineage'] or row['transport_generation']!=active['transport_generation']):
            active.update(end_monotonic_ns=row['monotonic_ns'],right_censored=True,boundary='LINEAGE_OR_TRANSPORT_CHANGED')
            intervals.append(active); active=None
        if row['crossed']:
            if active is None: active=dict(start_monotonic_ns=row['monotonic_ns'],last_observed_monotonic_ns=row['monotonic_ns'],
                book_lineage=row['book_lineage'],transport_generation=row['transport_generation'],after_forced_outage=row['monotonic_ns']>=first_fault)
            active['last_observed_monotonic_ns']=row['monotonic_ns']
        elif active is not None:
            active.update(end_monotonic_ns=row['monotonic_ns'],right_censored=False); intervals.append(active); active=None
    if active is not None:
        active.update(end_monotonic_ns=trial['core_ended_monotonic_ns'],right_censored=True); intervals.append(active)
    return dict(native_continuity_counts=dict(counts),within_lineage_gap_count=len(gaps),maximum_gap_size=max((row['gap_size'] for row in gaps),default=0),
        structural_error_observations=sum(not row['valid'] for row in structures),crossed_observations=len(cross),crossed_intervals=intervals,
        rollback_count=sum(row['rollback'] for row in structures),duplicate_application_count=sum(row['duplicate_application'] for row in structures),
        tail_mismatch_count=sum(not row['tail_matches'] for row in structures),pre_first_outage_clean=pre_clean,
        unseeded_or_silent_replacement_lineages=silent_replacements,
        pre_first_outage_integrity_defect=longrun_defect,post_outage_external_error=post_error,reconnect_lifecycle_defect=reconnect_defect,
        reconnect_success_count=len(successful_outages),rest_reseed_count=reseeds,no_reseed_observed_count=no_reseed,
        transport_generations=len(trial['transports']),book_lineages=len(trial['book_lineages']),unexpected_ack_keys=unexpected_ack_keys,
        stale_survival_candidate_examples=stale,blackout_appearance_candidate_examples=appeared,phase_fidelity=groups,
        interpretable=interpretable,natural_pass=pass_natural,arm_b_clean=arm_b_clean,conditional_arm_b_trigger=trigger_b,reseed_to_version_correct=reseed_correct)


def campaign_summary(trials,config,arm='NATURAL'):
    m=[trial['metrics'] for trial in trials]; native=Counter()
    for row in m: native.update(row['native_continuity_counts'])
    complete=len(trials)==(config['trial_count'] if arm=='NATURAL' else config['arm_b_trial_count'])
    passed=bool(complete and all(row['natural_pass'] if arm=='NATURAL' else row['arm_b_clean'] for row in m))
    verdict='PASS' if passed else 'LONG-RUN INTEGRITY DEFECT SUPPORTED' if any(row['pre_first_outage_integrity_defect'] for row in m) else 'RECONNECT LIFECYCLE DEFECT SUPPORTED' if any(row['reconnect_lifecycle_defect'] for row in m) else 'MIXED / INCONCLUSIVE'
    phases={}
    for phase in ('PRE_OUTAGE_1','POST_OUTAGE_1','PRE_OUTAGE_2','POST_OUTAGE_2','LONG_RUN_NORMAL'):
        phases[phase]=dict(checkpoints=sum(row['phase_fidelity'][phase]['checkpoints'] for row in m),
            aligned=sum(row['phase_fidelity'][phase]['aligned'] for row in m),unaligned=sum(row['phase_fidelity'][phase]['unaligned'] for row in m),
            near_touch_unexplained={kind:sum(row['phase_fidelity'][phase]['near_touch_unexplained'][kind] for row in m) for kind in KINDS},
            counts={label:{kind:sum(row['phase_fidelity'][phase]['counts'][label][kind] for row in m) for kind in KINDS} for label in LABELS})
    return dict(arm=arm,attempted=len(trials),successful=sum(trial['error'] is None for trial in trials),
        failed=sum(trial['error'] is not None for trial in trials),interpretable=sum(row['interpretable'] for row in m),
        passed=passed,verdict=verdict,final_statement='MEXC LONG-HORIZON DEEP BOOK INTEGRITY + FORCED RECONNECT v1: '+verdict,
        conditional_arm_b_required=arm=='NATURAL' and any(row['conditional_arm_b_trigger'] for row in m),
        native_continuity_counts=dict(native),within_lineage_gaps=sum(row['within_lineage_gap_count'] for row in m),
        maximum_gap_size=max((row['maximum_gap_size'] for row in m),default=0),
        reconnect_successes=sum(row['reconnect_success_count'] for row in m),rest_reseeds=sum(row['rest_reseed_count'] for row in m),
        no_reseed_observed=sum(row['no_reseed_observed_count'] for row in m),
        phase_fidelity=phases,unexpected_ack_keys=sorted({key for row in m for key in row['unexpected_ack_keys']}),
        claim_limit='No defect observed under the pinned lifecycle campaign' if passed else 'Defect or insufficient evidence under the pinned lifecycle campaign; no universal production claim')
