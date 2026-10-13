"""Hash every git-tracked file and every non-ignored untracked file outside the ER04 package.

Usage: python -X utf8 -B -s preservation.py <out_json>
"""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
REPO = PACKAGE.parent.parent
PREFIX = PACKAGE.relative_to(REPO).as_posix() + '/'


def git(*args):
    return subprocess.run(['git', '-C', str(REPO), *args], check=True, capture_output=True).stdout.decode('utf-8')


def snapshot():
    names = git('ls-files', '-z').split('\0') + git('ls-files', '-z', '--others', '--exclude-standard').split('\0')
    files = {}
    for name in sorted(set(n for n in names if n and not n.startswith(PREFIX))):
        path = REPO / name
        files[name] = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else 'MISSING'
    return dict(git_head=git('rev-parse', 'HEAD').strip(), files=files,
                status=sorted(l for l in git('status', '--porcelain').splitlines() if PREFIX not in l))


if __name__ == '__main__':
    snap = snapshot()
    Path(sys.argv[1]).write_text(json.dumps(snap, sort_keys=True, indent=1) + '\n', encoding='utf-8')
    print(snap['git_head'], len(snap['files']), 'files;', 'status:', snap['status'])
