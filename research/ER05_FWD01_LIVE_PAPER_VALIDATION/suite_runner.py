"""Run selected existing unittest owners with external networking forbidden."""
import argparse
import faulthandler
import importlib.util
import json
from pathlib import Path
import sys
import unittest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repository',required=True)
    parser.add_argument('--output',required=True)
    parser.add_argument('--module',action='append')
    parser.add_argument('--prefix',action='append')
    args=parser.parse_args()
    repository=Path(args.repository).resolve()
    output=Path(args.output).resolve()
    if output.is_relative_to(repository) or output.exists():
        parser.error('a new output outside the source tree is required')
    sys.path[:]=[str(repository)]+[entry for entry in sys.path if entry and
        Path(entry).resolve().is_relative_to(Path(sys.base_prefix).resolve())]
    spec=importlib.util.spec_from_file_location('suite_offline_guard',Path(__file__).with_name('offline.py'))
    guard=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(guard)
    faulthandler.dump_traceback_later(60,repeat=True)
    with guard.offline_only():
        suite=unittest.defaultTestLoader.loadTestsFromNames(args.module or ['run_tests'])
        if args.prefix:
            def selected(items):
                for item in items:
                    if isinstance(item,unittest.TestSuite):
                        yield from selected(item)
                    else:
                        module=item._testFunc.__module__ if isinstance(item,unittest.FunctionTestCase) else item.__class__.__module__
                        if any(module.startswith(prefix) for prefix in args.prefix):
                            yield item
            suite=unittest.TestSuite(selected(suite))
        result=unittest.TextTestRunner(verbosity=2).run(suite)
    faulthandler.cancel_dump_traceback_later()
    with output.open('x',encoding='utf-8') as stream:
        json.dump(dict(tests=result.testsRun,successful=result.wasSuccessful(),
            failures=[dict(test=test.id(),traceback=trace) for test,trace in result.failures],
            errors=[dict(test=test.id(),traceback=trace) for test,trace in result.errors]),stream,indent=1)
    return 0 if result.wasSuccessful() else 1


if __name__=='__main__':
    raise SystemExit(main())
