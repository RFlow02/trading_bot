"""Offline only: verify a Research recording and build observed/500ms/200ms channel evidence."""
import argparse
from pathlib import Path
from research.research_files.research_evidence import build, read_json
from research.research_files.research_recording import encoded


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recording', type=Path, required=True)
    parser.add_argument('--acquisition-report', type=Path)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = read_json(args.acquisition_report, 32*1024*1024) if args.acquisition_report else None
        result = build(args.recording, acquisition=report)
    except Exception as error:
        result = dict(status='UNAVAILABLE', reason=type(error).__name__+': '+str(error), operational_use=False)
    with args.output.open('xb') as target:
        target.write(encoded(result))
    print(result['status'])
    return 0 if result['status'] != 'UNAVAILABLE' else 2


if __name__ == '__main__':
    raise SystemExit(main())
