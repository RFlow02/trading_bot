from research.research_tests.test_mexc_reconnect_lifecycle import environment,seeded
from research.research_tests.test_mexc_book_coverage_models import seed,update
from research.mexc_book_instrumentation import freeze_snapshot
from research.mexc_reconnect_lifecycle import band_snapshot,classify_all_provenance,compare_actual_state


def test_exhausted_cache_sentinel_is_valid_seed_with_no_selected_push():
    config,evidence,exchange=environment()
    snapshot=seed(); snapshot['nonce']=1020
    assert exchange.get_cache_index(snapshot,[update()])==1
    assert evidence.seeds[-1]['selected_delta'] is None and evidence.seeds[-1]['first_applied'] is None
    assert evidence.seeds[-1]['snapshot']['nonce']==1020


def test_provenance_counts_every_difference_despite_bounded_examples():
    config,evidence,exchange=seeded(); config['mismatch_example_limit']=1; config['stale_example_limit']=1
    before=band_snapshot(evidence.book,evidence.bands,10)
    reference=freeze_snapshot(evidence.book)
    reference['bids']=[row for row in reference['bids'] if row[0] not in {99.99,99.98,99.8}]
    bracket=dict(aligned=True,straddles=False,next_event_index=None)
    comparison=compare_actual_state(evidence.book,reference,bracket,[],evidence.bands,config)
    counts,examples=classify_all_provenance(evidence.book,reference,comparison,[],evidence.bands,config,before,dict(bids=set(),asks=set()))
    assert counts['bids']['classified_difference_counts']['WS_ONLY']==3
    assert counts['bids']['candidate_counts']['stale_survival_candidate']==3 and len(examples)==1


def test_full_provenance_excludes_straddle_explained_difference():
    config,evidence,exchange=seeded(); before=band_snapshot(evidence.book,evidence.bands,10)
    reference=freeze_snapshot(evidence.book); reference['bids']=[row for row in reference['bids'] if row[0]!=99.99]
    events=[dict(delta=update(bids=[(99.99,0)]))]
    bracket=dict(aligned=True,straddles=True,next_event_index=0)
    comparison=compare_actual_state(evidence.book,reference,bracket,events,evidence.bands,config)
    counts,examples=classify_all_provenance(evidence.book,reference,comparison,events,evidence.bands,config,before,dict(bids=set(),asks=set()))
    assert counts['bids']['classified_difference_counts']=={} and examples==[]
