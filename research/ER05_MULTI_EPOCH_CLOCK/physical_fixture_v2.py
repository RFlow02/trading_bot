"""Physical fixture revision 2: validate frozen parent before deriving the separate Clock plan.

The first physical pilot correctly refused to treat a fresh local seed as the
frozen FWD acquisition shape. Keep that failed pilot. Here the parent plan still
passes its unmodified validator; the distinct synthetic plan declares its real
original observations and relies on the owned native segment preflight.
"""
import argparse
import json
from pathlib import Path
from unittest.mock import patch

from . import offline_fixture as fixture
from . import physical_fixture as physical


def run(output,metadata,*,duration=180,**options):
    original_builder=fixture.build_plan
    original_shape=fixture.archived_shape
    def build(fresh_shape,metadata,*,duration_s,**profile):
        plan,declaration=original_builder(original_shape(),metadata,duration_s=1800,**profile)
        declaration=json.loads(json.dumps(declaration))
        declaration.update(profile='STARK_MULTI_EPOCH_PHYSICAL_SYNTHETIC_V1',
                           status='SEPARATE_SYNTHETIC_CLOCK_DECLARATION_NOT_FWD_PROFILE')
        declaration['timing']['assumptions']=fresh_shape['supervised_diagnostics']['local_discipline_declaration']
        plan['synthetic_seed_declaration']=declaration['timing']['assumptions']
        return plan,declaration
    with patch.object(fixture,'build_plan',build):
        return physical.run(output,metadata,duration=duration,**options)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',required=True);parser.add_argument('--metadata',required=True)
    parser.add_argument('--duration',type=int,default=180)
    parser.add_argument('--progressive',action='store_true');parser.add_argument('--trade-id-store',action='store_true')
    parser.add_argument('--segment-frames',type=int,help='D-LR-10: sealed segments of this many frames (default policy otherwise)')
    parser.add_argument('--live-renewer',action='store_true',help="renew with the live runner's LiveRenewer")
    parser.add_argument('--provisional',action='store_true',help='D-LR-10 provisional verification after each seal')
    parser.add_argument('--journal-dictionary',help='journal container 7 with the shipped dictionary of this SHA-256')
    args=parser.parse_args();meta=json.loads(Path(args.metadata).read_bytes())
    meta=meta.get('markets',meta).get('ETH/USDT',meta)
    segments=None
    if args.segment_frames:
        from recovery.recovery_files.evidence_segments import DEFAULT_POLICY
        segments=dict(DEFAULT_POLICY,max_frames=args.segment_frames)
    result=run(args.output,meta,duration=args.duration,progressive=args.progressive,trade_id_store=args.trade_id_store,
               live_renewer=args.live_renewer,provisional=args.provisional,journal_dictionary=args.journal_dictionary,**({} if segments is None else dict(segments=segments)))
    print(json.dumps({k:result[k] for k in ('summary','evidence','physical_elapsed_s','renewals','violations')}))


if __name__=='__main__':main()
