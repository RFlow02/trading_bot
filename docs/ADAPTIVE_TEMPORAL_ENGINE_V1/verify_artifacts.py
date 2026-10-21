"""Verify saved artifact contents; text hashes are LF-normalized for Git portability."""
from pathlib import Path
import hashlib,json
ROOT=Path(__file__).resolve().parent
manifest=json.loads((ROOT/'ARTIFACT_MANIFEST.json').read_bytes())
errors=[]
for rel,item in manifest['files'].items():
    p=(ROOT/rel).resolve()
    if not p.is_relative_to(ROOT.resolve()):raise ValueError('manifest path escape')
    if not p.is_file():errors.append(rel+': missing');continue
    raw=p.read_bytes();normalized=raw.replace(b'\r\n',b'\n') if item['text_lf'] else raw
    if hashlib.sha256(normalized).hexdigest()!=item['sha256']:errors.append(rel+': digest differs')
if errors:raise SystemExit('\n'.join(errors))
print(json.dumps(dict(verified=len(manifest['files']),errors=0,semantics=manifest['semantics'])))
