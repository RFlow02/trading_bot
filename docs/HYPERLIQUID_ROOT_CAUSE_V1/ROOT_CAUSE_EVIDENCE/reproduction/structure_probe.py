"""AST graph with scope labels plus actual import closure; no exchange objects."""
from pathlib import Path
import ast,sys,json,importlib,importlib.metadata,hashlib,time,subprocess
ROOT=Path(__file__).resolve().parent;repo=Path(sys.argv[1]).resolve();label=sys.argv[2];sys.path.insert(0,str(repo))
targets=['research.research_files.research_evidence','market_data.market_files.market_observer',
'market_data.market_files.validated_mexc','research.research_files.hyperliquid_v2_evidence',
'research.research_files.hyperliquid_v2_channels','research.research_files.hyperliquid_v2_plan',
'research.research_files.research_readiness','pair_selection.selector_files.research_selector_v2',
'research.run_hyperliquid_v2','research.run_hyperliquid_v2_diagnostics']
edges=[]
class Imports(ast.NodeVisitor):
    def __init__(self,module):self.module=module;self.scope=['MODULE']
    def visit_FunctionDef(self,n):
        self.scope.append(n.name);self.generic_visit(n);self.scope.pop()
    visit_AsyncFunctionDef=visit_FunctionDef
    def visit_Import(self,n):
        for a in n.names:edges.append(dict(source=self.module,target=a.name,line=n.lineno,scope='.'.join(self.scope)))
    def visit_ImportFrom(self,n):
        if not n.level and n.module:edges.append(dict(source=self.module,target=n.module,line=n.lineno,scope='.'.join(self.scope),names=[a.name for a in n.names]))
for folder in ('common','research','market_data','pair_selection','recovery','replay','orchestration','integration'):
    for path in (repo/folder).rglob('*.py'):
        if any(x.endswith('_tests') for x in path.parts):continue
        Imports(path.relative_to(repo).with_suffix('').as_posix().replace('/','.')).visit(ast.parse(path.read_text(encoding='utf-8-sig')))
started=time.perf_counter();importlib.import_module('research.research_files.hyperliquid_v2_evidence')
importlib.import_module('research.run_hyperliquid_v2')
runtime=sorted(name for name in sys.modules if name=='ccxt' or name.startswith('ccxt.') or
    any(name==t or name.startswith(t+'.') for t in ('market_data','research','common','pair_selection','orchestration','recovery','replay','integration')))
result=dict(label=label,head=subprocess.check_output(['git','rev-parse','HEAD'],cwd=repo).decode().strip(),
    direct_targets=[x for x in edges if x['source'] in targets],all_project_edges=edges,
    actual_imported_modules=runtime,ccxt_loaded='ccxt' in sys.modules,
    mexc_loaded=[x for x in runtime if 'mexc' in x],elapsed_seconds=time.perf_counter()-started,
    distinction='AST includes function-local dependencies; actual import closure is observed, not exchange initialization')
(ROOT/'analysis'/('DEPENDENCIES_'+label+'.json')).write_text(json.dumps(result,indent=2),encoding='utf-8')
print(json.dumps(dict(label=label,ccxt_loaded=result['ccxt_loaded'],mexc_loaded=result['mexc_loaded'],modules=len(runtime),seconds=result['elapsed_seconds'])))
if label=='candidate':
    distribution=importlib.metadata.distribution('ccxt');files={}
    for rel in ('ccxt/hyperliquid.py','ccxt/pro/hyperliquid.py'):
        path=distribution.locate_file(rel);raw=path.read_bytes()
        files[rel]=dict(path=str(path),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
    (ROOT/'analysis/INSTALLED_CCXT.json').write_text(json.dumps(dict(version=distribution.version,files=files),indent=2),encoding='utf-8')
