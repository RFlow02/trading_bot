from pathlib import Path
import collections, hashlib, json, re

OUT = Path(__file__).resolve().parent
SNAP = OUT / 'snapshot'
REAL = Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
inventory = json.loads((OUT/'inventory.json').read_text())
manifest = json.loads((OUT/'source_manifest_before.json').read_text())
lines = ['# Inventario completo dei sorgenti Python', '',
         'Fotografia byte per byte del working tree operativo al commit 9dcc77d3777784d240b1c481b1817c9f5c64120f, incluse le modifiche locali tracciate.', '',
         'L’inventario è esaustivo sui file Python tracciati; l’analisi di merito nel report si concentra sui contratti e percorsi critici. Il parsing AST non equivale a una verifica manuale di ogni riga.', '']
for component in sorted({n.split('/')[0] for n in inventory}):
    lines += ['## '+component, '', '| File | Righe | Classi / funzioni |', '|---|---:|---|']
    for rel, item in inventory.items():
        if rel.split('/')[0] != component:
            continue
        label = f'[{rel}]({(REAL/rel).as_posix()})'
        names = [f'{v["name"]}:{v["line"]}' for v in item['classes']]
        names += [f'{v["name"]}:{v["line"]}' for v in item['functions'] if not v['name'].startswith('_')]
        lines.append(f'| {label} | {item["lines"]} | '+', '.join(names)+' |')
    lines.append('')
(OUT/'SOURCE_INVENTORY.md').write_text('\n'.join(lines),encoding='utf-8')
lines = ['# Indice documentale e dichiarazioni di stato', '',
         '383 documenti Markdown tracciati, indicizzati senza eseguirne script o comandi. Le dichiarazioni sono storiche: fanno fede commit, codice e prove correnti del report.', '']
for rel in sorted(n for n in manifest if n.endswith('.md')):
    body = (SNAP/rel).read_text(encoding='utf-8-sig')
    heading = next((s.lstrip('# ').strip() for s in body.splitlines() if s.startswith('#')), rel)
    statements = [f'{i}: {s[:250]}' for i,s in enumerate(body.splitlines(),1)
                  if re.search(r'NOT PRODUCTION|NOT QUALIFIED|NOT_QUALIFIED|FROZEN WITH|PROPOSTA|PROTOTYPE|DECLARED|research.only|shadow.only',s,re.I)]
    lines += [f'## [{rel}]({(REAL/rel).as_posix()})', '', heading, '']
    lines += ['- '+s for s in statements[:5]]
    lines.append('')
(OUT/'DOCUMENT_INDEX.md').write_text('\n'.join(lines),encoding='utf-8')
components = sorted({n.split('/')[0] for n in inventory if '/' in n})
graph = {}
for component in components:
    graph[component] = sorted({i.split('.')[0] for n,v in inventory.items() if n.startswith(component+'/')
                              and not re.search(r'(^|/)[^/]*tests?(/|$)',n)
                              for i in v['imports'] if i.split('.')[0] in components and i.split('.')[0]!=component})
(OUT/'component_import_graph.json').write_text(json.dumps(graph,indent=2),encoding='utf-8')
print(json.dumps(dict(python_files=len(inventory),documents=383,component_imports=graph),indent=2))
