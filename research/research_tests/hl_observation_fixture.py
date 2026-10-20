"""Complete synthetic recording with a genuinely truncated twenty-level prefix."""
from pathlib import Path
from orchestration.orchestration_tests.hyperliquid_fixture import header,WALL
from research.research_tests.test_hyperliquid_observation_contract import profile_plan,snapshot
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import code_manifest
from common.research_encoding import digest
from replay.replay_files.hyperliquid_recording import HyperliquidRecording


def record_observations(root,*,size='1',omit_bbo=False,l2_fast=False):
    plan=profile_plan();root=Path(root);root.mkdir(parents=True,exist_ok=True)
    if l2_fast:plan['l2_fast']=True
    anchor=dict(clock_domain_id=plan['clock_domain_id'],mono_ns=1000000000000,wall_ms=WALL)
    for window in plan['windows']:
        start=anchor['mono_ns']+(window['start_wall_ms']-WALL)*1000000
        end=start+90000000000
        h=dict(schema='STARK_HL_RESEARCH_WINDOW_V1',plan_sha256=digest(plan),window=window,code_manifest=code_manifest(),
            start_ns=start,end_ns=end,clock_anchor=anchor,candles=header()['candles'],data_origin=plan['purpose'],
            candles_known_at_wall_ms={i['coin']:window['start_wall_ms'] for i in plan['instruments']})
        cap=HyperliquidRecording(root/window['id'],header=h);state=ResearchChannels(plan)
        for dt in range(0,90001,100):
            wall=window['start_wall_ms']+dt;ns=start+dt*1000000
            for instrument in plan['instruments']:
                coin=instrument['coin']
                if dt%200==0:
                    frames=[dict(channel='l2Book',data=snapshot(coin,wall,size))]
                    if l2_fast:
                        frames[0]['data']['levels']=[side[:5] for side in frames[0]['data']['levels']]
                        frames[0]['data']['fast']=True
                    if not omit_bbo:frames.append(dict(channel='bbo',data=dict(coin=coin,time=wall,
                        bbo=[dict(px='100',sz='1',n=1),dict(px='101',sz='1',n=1)])))
                else:frames=[dict(channel='trades',data=[dict(coin=coin,time=wall,tid=dt*2+j,side=side,px='100.5',sz='1')
                    for j,side in enumerate(('A','B'))])]
                for frame in frames:
                    frame.update(received_ms=ns//1000000,received_wall_ms=wall)
                    cap.append('frame',frame);state.frame(frame)
            if dt%500==0:
                cap.append('checkpoint',dict(monotonic_ns=ns,wall_ms=wall,rows=state.checkpoint(ns,wall)))
        cap.append('seal',dict(status='COMPLETE',start_ns=start,end_ns=end,frames=state.frames,
            events=len(state.events),checkpoint_sha256=digest(state.checkpoints.summary())))
        cap.close()
    return plan
