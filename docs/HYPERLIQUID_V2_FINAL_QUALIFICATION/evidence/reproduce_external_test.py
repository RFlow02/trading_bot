from pathlib import Path
import sys,importlib.util,unittest
repo=Path(sys.argv[1]).resolve();sys.path.insert(0,str(repo))
spec=importlib.util.spec_from_file_location('external_qualification',Path(__file__).parent/'checkout/research/research_tests/test_hyperliquid_v2_qualification.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
suite=unittest.defaultTestLoader.loadTestsFromName('QualificationTests.'+sys.argv[2],module)
result=unittest.TextTestRunner(verbosity=2).run(suite);raise SystemExit(not result.wasSuccessful())
