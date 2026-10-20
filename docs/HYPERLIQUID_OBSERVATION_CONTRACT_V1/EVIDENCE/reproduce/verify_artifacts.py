"""Portable read-only verifier for a delivered audit directory and optional repo."""
from pathlib import Path
import hashlib,json,sys,zipfile
root=Path(sys.argv[1]);manifest=json.loads((root/'ARTIFACT_MANIFEST.json').read_bytes())
for rel,expected in manifest['files'].items():
    raw=(root/rel).read_bytes()
    if not rel.endswith('.zip'):raw=raw.replace(b'\r\n',b'\n')
    assert hashlib.sha256(raw).hexdigest()==expected,rel
    if rel.endswith('.zip'):
        with zipfile.ZipFile(root/rel) as z:assert z.testzip() is None,rel
if len(sys.argv)>2:
    repo=Path(sys.argv[2]);source=json.loads((root/'EVIDENCE/SOURCE_PROFILE_MANIFEST.json').read_bytes())['source']
    for rel,expected in source['files'].items():
        assert hashlib.sha256((repo/rel).read_bytes().replace(b'\r\n',b'\n')).hexdigest()==expected,rel
print(json.dumps(dict(artifacts=len(manifest['files']),checks='PASS')))
