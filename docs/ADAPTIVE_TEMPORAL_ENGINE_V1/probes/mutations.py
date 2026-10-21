"""Six in-memory semantic mutants; checkout sources are never written."""
import argparse,sys,types,unittest,io,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT))
from common.research_encoding import encoded
from research.research_tests import test_temporal_engine as tests


def main():
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    source=(ROOT/'common/temporal_engine.py').read_text(encoding='utf-8')
    mutants=[('LAG_INCLUSIVE_BOUNDARY','elif lag>cap:','elif lag>=cap:'),
        ('HORIZON_SIGN','target=event.received_ns+horizon;lag=','target=event.received_ns-horizon;lag='),
        ('GAP_JOIN',"state['epoch']+=1","state['epoch']+=0"),
        ('DELAYED_PROCESSING_ENTRY',"i=min(i,bisect_right(state['availability'],event.received_ns)-1)","i=min(i,bisect_right(state['availability'],event.available_ns)-1)"),
        ('DELAYED_PROCESSING_CADENCE',"state['pending'][0].available_ns<=event.received_ns","state['pending'][0].available_ns<=event.available_ns"),
        ('MARKOUT_SIGN',"((mid-price) if side=='BID' else (price-mid))","((price-mid) if side=='BID' else (mid-price))")]
    rows=[];original_engine=tests.Engine;original_event=tests.Event
    for name,before,after in mutants:
        if source.count(before)!=1:raise ValueError('unique mutation target required: '+name)
        module=types.ModuleType('common.temporal_engine_audit_mutant');module.__package__='common';sys.modules[module.__name__]=module
        exec(compile(source.replace(before,after),name,'exec'),module.__dict__)
        tests.Engine=module.TemporalObservationEngine;tests.Event=module.ObservationEvent
        suite=unittest.TestSuite(unittest.defaultTestLoader.loadTestsFromTestCase(c) for c in (tests.FixedEngineTests,tests.AdaptiveTests))
        stream=io.StringIO();result=unittest.TextTestRunner(stream=stream,verbosity=1).run(suite)
        rows.append(dict(mutant=name,killed=not result.wasSuccessful(),tests=result.testsRun,
            failures=[t.id() for t,_ in result.failures],errors=[t.id() for t,_ in result.errors],output=stream.getvalue()))
    tests.Engine=original_engine;tests.Event=original_event
    a.output.write_bytes(encoded(dict(method='IN_MEMORY_SEMANTIC_MUTATION; SAME_TESTS_NO_SOURCE_EDITS',mutants=rows,
        killed=sum(r['killed'] for r in rows),total=len(rows))))
    print(json.dumps({r['mutant']:r['killed'] for r in rows},indent=2))


if __name__=='__main__':main()
