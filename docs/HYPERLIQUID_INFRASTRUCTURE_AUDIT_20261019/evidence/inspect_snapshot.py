from pathlib import Path
import ast, collections, hashlib, json, shutil, subprocess

SOURCE = Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
OUT = Path(__file__).resolve().parent
SNAP = OUT / 'snapshot'
paths = subprocess.check_output(['git', '--git-dir=' + str(SOURCE / '.git'), 'ls-files', '-z']).decode().split('\0')
manifest, inventory, deps, issues = {}, {}, {}, []
for rel in filter(None, paths):
    source = SOURCE / rel
    if not source.is_file():
        issues.append({'path': rel, 'issue': 'tracked missing'})
        continue
    raw = source.read_bytes()
    manifest[rel] = hashlib.sha256(raw).hexdigest()
    dest = SNAP / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(raw)
    if source.suffix != '.py':
        continue
    try:
        tree = ast.parse(raw, filename=rel)
    except SyntaxError as error:
        issues.append({'path': rel, 'issue': str(error)})
        continue
    imports = sorted({n.module or '' for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} |
                     {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names})
    classes = [{'name': n.name, 'line': n.lineno} for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    funcs = [{'name': n.name, 'line': n.lineno, 'end': n.end_lineno} for n in ast.walk(tree)
             if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    inventory[rel] = dict(lines=len(raw.splitlines()), imports=imports, classes=classes, functions=funcs)
    top = rel.split('/')[0]
    deps.setdefault(top, collections.Counter()).update(i.split('.')[0] for i in imports)
(OUT / 'source_manifest_before.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
(OUT / 'inventory.json').write_text(json.dumps(inventory, indent=2), encoding='utf-8')
(OUT / 'dependencies.json').write_text(json.dumps(deps, indent=2), encoding='utf-8')
(OUT / 'snapshot_issues.json').write_text(json.dumps(issues, indent=2), encoding='utf-8')
print(json.dumps(dict(snapshot=str(SNAP), tracked_files=len(manifest), python_files=len(inventory),
                      python_lines=sum(v['lines'] for v in inventory.values()), issues=issues), indent=2))
