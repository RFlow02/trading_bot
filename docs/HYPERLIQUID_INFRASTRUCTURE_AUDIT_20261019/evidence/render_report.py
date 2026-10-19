from pathlib import Path
import hashlib, json, re

OUT = Path(__file__).resolve().parent
REAL = Path(r'C:\Users\flavi\Documents\Python\Progetti\trading_bot')
SITE = Path(r'C:\Users\flavi\Documents\Python\Progetti\stark_runtime\py3.14.7-sqlite3.54.0\Lib\site-packages')
tests = json.loads((OUT/'TEST_EVIDENCE.json').read_text())
preserved = json.loads((OUT/'preservation.json').read_text())
same_git = (OUT/'git_status_before.txt').read_bytes()==(OUT/'git_status_after.txt').read_bytes()
assert same_git and not preserved['original_changed'] and not preserved['audit_snapshot_changed']
body = (OUT/'REPORT.template.md').read_text(encoding='utf-8')
def link(name, label=None):
    return f'[{label or name}](<{(OUT/name).as_posix()}>)'
test_section = '''| Controllo | Esito corrente |
|---|---|
| Parsing di tutti i sorgenti Python tracciati | 727 file, nessun errore sintattico |
| Suite FULL, stessa collection del runner del repository | 4.389 test / 255 moduli; 325,46 s; 4.383 pass, 3 skip, 3 ERROR nel run raw |
| Rerun di due moduli con guard audit corretto | 16/16 pass, compresi i tre ID precedentemente in errore; stessi sorgenti e test |
| Evidenza combinata per ID | **4.386 pass, 3 skip, zero errori irrisolti su 4.389 ID** |
| Completezza della raccolta | zero identity problems, zero fixture error; nessun test mancante o duplicato nel run FULL |
| Determinismo mirato | 78/78 pass per ciascuno dei seed 0 e 12345; stessi ID/esiti; OMS confronta payload con riferimento fisso |
| Runtime attestation | QUALIFIED_RUNTIME, Python 3.14.7, DLL SQLite 3.54.0 effettivamente caricata |
| Verifica integrale runtime | VERIFIED, 4.670 file, zero missing/extra/changed |
| Dependency consistency offline | pip check: nessun requisito dichiarato incompatibile |
| Conservazione repository | 1.898 hash tracciati identici; stato Git prima/dopo identico; HEAD invariato |

**Interpretazione rigorosa:** il report raw FULL conserva correttamente verdict FAIL. I suoi tre errori sono RUNTIME_IMPORT_PATH_OUTSIDE_RUNTIME: il controllo esterno dell’audit aggiungeva il proprio percorso agli import, e l’attestazione lo rifiutava. È stato rimosso soltanto quel percorso dopo l’installazione dell’audit hook, poi ripetuti i due moduli invariati. Non è stato eseguito un secondo FULL interamente verde; l’evidenza finale combina il FULL con il rerun e conserva entrambi. Nessun test è stato saltato o indebolito per ottenere il risultato.

Prima del run utilizzabile sono stati interrotti due tentativi non qualificanti: il primo guard bloccava anche il socketpair locale di asyncio; nel secondo la sandbox Windows impediva il completamento del socketpair. Il run da 325,46 s è stato eseguito consentendo il solo funzionamento locale necessario. Questi tentativi non entrano nei conteggi di qualifica. Le variabili d’ambiente sono state limitate a una allowlist di sistema, senza credenziali. Il guard blocca connessioni esterne nei processi che lo caricano; i sotto-processi Python con -E ignorano PYTHONPATH, quindi il guard non è una prova di isolamento OS universale. I test di quei percorsi sono stati esaminati come offline e non sono state attivate modalità live.

I tre skip sono già espliciti nel repository: due metodi ereditati dell’accelerazione v2, coperti rispettivamente da test v3/v4, e un confronto diagnostico v2 non applicabile a sessioni v4. ID e motivi integrali sono nell’allegato dei test. Non sono test Hyperliquid saltati dall’audit.

La suite include crash di processo, journal/WAL, duplicate/late fill, timing e clock, evidence tampering, bounded state, lifecycle e gate. Il risultato non estende queste prove a un venue remoto. I vecchi report con 3.373/4.098 test e otto problemi Research sono storici; il presente audit usa i conteggi e gli ID correnti.
'''
body = body.replace('{{TEST_SUMMARY}}',test_section)
artifacts = [
 ('TEST_EVIDENCE.md','Esiti per componente, errori/rerun e skip'),
 ('TEST_EVIDENCE.json','Evidenza test strutturata con report FULL originale'),
 ('suite_verified/SUITE_REPORT.json','Report raw FULL e identity verification'),
 ('rerun_attestation.ndjson','Esiti del rerun, per test ID'),
 ('offline_probes.json','Sonde sintetiche e hash dell’adapter installato'),
 ('runtime_evidence.json','Attestazione, verifica runtime e dependency check osservati'),
 ('SOURCE_INVENTORY.md','Inventario completo dei 727 sorgenti Python'),
 ('DOCUMENT_INDEX.md','Indice dei 383 documenti Markdown e dichiarazioni di stato'),
 ('inventory.json','AST: import, classi e funzioni con linee per ogni sorgente'),
 ('component_import_graph.json','Dependency map statica per componente'),
 ('source_manifest_before.json','SHA-256 iniziali dei 1.898 file tracciati'),
 ('source_manifest_after.json','SHA-256 finali del repository operativo'),
 ('preservation.json','Confronto repository/copia e conservazione dei sorgenti'),
 ('git_status_before.txt','Stato Git iniziale'),
 ('git_status_after.txt','Stato Git finale identico'),
 ('local_source_diff.patch','Modifica locale preesistente, non applicata dall’audit'),
 ('offline_probes.py','Script diagnostico riproducibile, senza firma o trasporto reale'),
 ('AUDIT_MANIFEST.json','Manifest degli artefatti finali')]
body = body.replace('{{ARTIFACTS}}','\n'.join('- '+link(name,label) for name,label in artifacts))
refs=[]
def replace(match):
    ref=match.group(1).strip()
    rel,line=ref.rsplit(':',1)
    base=SITE if rel.startswith('@ccxt/') else REAL
    path=base/rel.removeprefix('@')
    assert path.is_file(),ref
    assert 0<int(line)<=len(path.read_bytes().splitlines()),ref
    refs.append(dict(file=str(path),line=int(line)))
    return f'[{rel.removeprefix("@")}:{line}](<{path.as_posix()}:{line}>)'
body=re.sub(r'\[\[([^\]]+)\]\]',replace,body)
assert '{{' not in body
(OUT/'REPORT_COMPLETO.md').write_text(body,encoding='utf-8')
(OUT/'report_source_references.json').write_text(json.dumps(refs,indent=2),encoding='utf-8')
keep = {name for name,label in artifacts if name!='AUDIT_MANIFEST.json'} | {
    'REPORT_COMPLETO.md','report_source_references.json','determinism_seed0.ndjson','determinism_seed12345.ndjson',
    'suite_verified_console.log','suite_verified_execution.json','rerun_attestation_execution.json',
    'guard/sitecustomize.py','run_offline.py','finalize_evidence.py','render_report.py','inspect_snapshot.py','build_appendices.py'}
manifest={name:hashlib.sha256((OUT/name).read_bytes()).hexdigest() for name in sorted(keep)}
(OUT/'AUDIT_MANIFEST.json').write_text(json.dumps(dict(repository=str(REAL),head='9dcc77d3777784d240b1c481b1817c9f5c64120f',
    git_status_identical=same_git,files=manifest),indent=2),encoding='utf-8')
print(json.dumps(dict(report=str(OUT/'REPORT_COMPLETO.md'),words=len(body.split()),
    source_references_checked=len(refs),artifact_files=len(manifest),git_status_identical=same_git),indent=2))
