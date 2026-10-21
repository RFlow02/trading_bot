from pathlib import Path
import sys,subprocess,json,hashlib
BASE=Path(__file__).resolve().parent;repo=Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
def git(*args):return subprocess.check_output(['git',*args],cwd=repo).decode()
paths=git('ls-files','--cached','--others','--exclude-standard','-z').split('\0')
snapshot=dict(head=git('rev-parse','HEAD').strip(),branch=git('branch','--show-current').strip(),status=git('status','--porcelain=v1','--untracked-files=all','-z'),
    files={p:hashlib.sha256((repo/p).read_bytes()).hexdigest() for p in paths if p and (repo/p).is_file()})
target=BASE/sys.argv[1];target.write_text(json.dumps(snapshot,indent=2),encoding='utf-8')
previous=json.loads((BASE.parent/'hl_migration_20261020/original_before_publish.json').read_bytes())
print(json.dumps(dict(files=len(snapshot['files']),head=snapshot['head'],branch=snapshot['branch'],
    changed_since_previous_task=[p for p,h in previous['files'].items() if snapshot['files'].get(p)!=h],
    status_same_as_previous_task=snapshot['status']==previous['status'])))
