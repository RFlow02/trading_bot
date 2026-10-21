"""Offline normalized JSONL -> versioned temporal evidence. No exchange clients."""
import argparse,json
from pathlib import Path
from common.temporal_config import TemporalConfig,strict_json
from common.temporal_engine import ObservationEvent,TemporalObservationEngine
from common.research_encoding import encoded


def read_config(path):
    with Path(path).open('rb') as source:raw=source.read(1024*1024+1)
    if len(raw)>1024*1024:raise ValueError('TEMPORAL_CONFIGURATION_BYTE_BUDGET')
    return TemporalConfig.from_payload(strict_json(raw.decode('utf-8')))


def run(input_path,configuration,output,*,start_ns,end_ns):
    config=read_config(configuration)
    def events():
        with Path(input_path).open(encoding='utf-8') as source:
            while True:
                line=source.readline(16385)
                if not line:break
                if len(line.encode('utf-8'))>16384:raise ValueError('TEMPORAL_INPUT_LINE_BYTE_BUDGET')
                if not line.strip():raise ValueError('TEMPORAL_EMPTY_INPUT_LINE')
                yield ObservationEvent(**strict_json(line))
    report=TemporalObservationEngine(config).run(events(),start_ns=start_ns,end_ns=end_ns)
    with Path(output).open('xb') as target:target.write(encoded(report))
    return dict(output=str(output),configuration_sha256=config.sha256,input_sha256=report['normalized_input_sha256'],
        results=len(report['results']),operational_use=False)


def run_streaming(input_path,configuration,output,*,start_ns,end_ns):
    from research.research_files.temporal_stream_io import stream_evidence
    config=read_config(configuration)
    def events():
        with Path(input_path).open(encoding='utf-8') as source:
            while True:
                line=source.readline(16385)
                if not line:break
                if len(line.encode('utf-8'))>16384:raise ValueError('TEMPORAL_INPUT_LINE_BYTE_BUDGET')
                if not line.strip():raise ValueError('TEMPORAL_EMPTY_INPUT_LINE')
                yield ObservationEvent(**strict_json(line))
    footer=stream_evidence(events(),output,config=config,start_ns=start_ns,end_ns=end_ns)
    return dict(output=str(output),configuration_sha256=config.sha256,completion=footer,operational_use=False)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('input','configuration','output'):p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--start-ns',type=int,required=True);p.add_argument('--end-ns',type=int,required=True)
    p.add_argument('--batch',action='store_true',help='Explicit compatibility JSON report: retains complete output in RAM')
    a=p.parse_args(argv)
    action=run if a.batch else run_streaming
    print(json.dumps(action(a.input,a.configuration,a.output,start_ns=a.start_ns,end_ns=a.end_ns),sort_keys=True))


if __name__=='__main__':main()
