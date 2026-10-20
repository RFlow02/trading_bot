from pathlib import Path
import sys,importlib.util,unittest
repo=Path(sys.argv[1]).resolve();path=Path(sys.argv[2]).resolve();sys.path.insert(0,str(repo))
spec=importlib.util.spec_from_file_location('root_cause_probe',path);module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromModule(module))
raise SystemExit(not result.wasSuccessful())
