"""Reconstruct the interim missing-empty-window guard without editing sources."""
import inspect,sys
from pathlib import Path
sys.path.insert(0,str(Path(sys.argv[1]).resolve()))
from common.temporal_config import TemporalConfig
from common.temporal_engine import ObservationEvent,TemporalObservationEngine
from research.research_files import temporal_adapter as adapter
from research.research_tests.hl_v2_fixture import plan_fixture

config=TemporalConfig();plan=plan_fixture();plan['temporal_config']=config.payload()
q=ObservationEvent('V','TOKEN','TOP','q','QUOTE',1,'CLOCK',source_ns=1,bid=99.,ask=101.)
reports=[TemporalObservationEngine(config).run([q],start_ns=1,end_ns=100),
    TemporalObservationEngine(config).run([],start_ns=101,end_ns=200)]
windows=[dict(id=str(i),regime=plan['windows'][i]['regime'],start_ns=report['start_ns'],end_ns=report['end_ns'],
    acquisition_status='COMPLETE',channel={'simultaneous_coverage_lower_bound':1},temporal_evidence={'report':report}) for i,report in enumerate(reports)]
block="        if report['clock_domain'] is None and report['input_event_count']==0 and not report['results']:\n            failures.append(w['id']);continue\n"
source=inspect.getsource(adapter.evaluate_temporal_campaign)
assert source.count(block)==1
namespace=dict(adapter.__dict__);exec(compile(source.replace(block,''),'INTERIM_EMPTY_WINDOW_GUARD_REMOVED','exec'),namespace)
print('DIAGNOSTIC RECONSTRUCTION of the interim strict-clock failure; original overwritten console log is not claimed preserved.')
try:namespace['evaluate_temporal_campaign'](windows,plan)
except ValueError as error:print('RED:',type(error).__name__,str(error))
else:raise AssertionError('interim clock failure not reproduced')
result=adapter.evaluate_temporal_campaign(windows,plan)
assert result['state']=='INSUFFICIENT_OR_UNQUALIFIED'
assert 'TEMPORAL_WINDOWS_MISSING_OR_CONFIG_DIFFERENT' in result['reasons']
print('GREEN:',result['state'],result['reasons'])
