"""Write a SHA256 freeze manifest of protocol documents, configuration, scripts, pre-freeze outputs and inputs.

Usage: python -X utf8 -B -s freeze.py <out_json> <stage_label>
"""
import datetime
import json
import platform
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import er04_core as core  # noqa: E402

PACKAGE = HERE.parent


def main(out, stage):
    inputs = json.loads((PACKAGE / 'config' / 'ER04_INPUTS.json').read_text(encoding='utf-8'))
    local = sorted(p for p in PACKAGE.rglob('*') if p.is_file() and p.suffix in ('.md', '.json', '.py')
                   and 'manifests' not in p.relative_to(PACKAGE).parts and p.name not in (
                       'PREDICTIVE_RESULTS.json',) and not p.name.startswith(('PREDICTIVE_RESULTS', 'STATISTICAL_VALIDATION',
                       'CAUSALITY_TESTS', 'ADVERSARIAL_REVIEW', 'LIMITATIONS', 'FINAL_DECISION', 'README')))
    files = {p.relative_to(PACKAGE).as_posix(): core.sha256_file(p) for p in local}
    pres = PACKAGE / 'manifests' / 'PRESERVATION_BEFORE.json'
    files['manifests/PRESERVATION_BEFORE.json'] = core.sha256_file(pres)
    external = {}
    for s in inputs['sessions']:
        for key in ('raw', 'summary', 'manifest'):
            external[s[key]] = core.sha256_file(s[key])
    head = subprocess.run(['git', '-C', str(PACKAGE.parent.parent), 'rev-parse', 'HEAD'], capture_output=True, check=True).stdout.decode().strip()
    doc = dict(stage=stage, utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), git_head=head,
               python=sys.version, executable=sys.executable, executable_sha256=core.sha256_file(sys.executable),
               platform=platform.platform(), package_files=files, external_inputs=external)
    Path(out).write_text(json.dumps(doc, sort_keys=True, indent=1) + '\n', encoding='utf-8')
    print(stage, doc['utc'], len(files), 'package files', len(external), 'external inputs')


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
