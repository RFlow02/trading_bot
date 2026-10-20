import sys,json,unittest
from pathlib import Path
BASE=Path(__file__).resolve().parent;sys.path.insert(0,str(BASE.parents[3]))
from research.research_tests.hl_v2_fixture import plan_fixture
from orchestration.hyperliquid_v2_campaign import HyperliquidV2Campaign
from orchestration.orchestration_tests.hyperliquid_fixture import header,WALL


class QualificationBoundaryTest(unittest.TestCase):
    def test_unqualified_research_cost_profile_never_enters_registry(self):
        campaign=object.__new__(HyperliquidV2Campaign);campaign.selection=None
        campaign.v2_plan=plan_fixture();campaign.header=header()
        campaign.header['qualification_receipt']['v2_profile_sha256']='UNQUALIFIED_OTHER_PROFILE'
        campaign.v2_decision=dict(ranking=['@1'],known_at_wall_ms=WALL,maximum_age_ms=100)
        campaign._start_selection=lambda frame:None
        campaign.select(dict(received_wall_ms=WALL+1))
        self.assertEqual(campaign.selection['ranking'],[])


if __name__=='__main__':
    result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(QualificationBoundaryTest))
    (BASE/sys.argv[1]).write_text(json.dumps(dict(tests=result.testsRun,failures=[dict(test=str(t),traceback=x) for t,x in result.failures],
        errors=[dict(test=str(t),traceback=x) for t,x in result.errors]),indent=2),encoding='utf-8')
    sys.exit(not result.wasSuccessful())
