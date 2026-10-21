"""Real HL envelope shapes, entirely synthetic prices/times. Never public evidence."""
from dataclasses import asdict
from pathlib import Path
from orchestration.orchestration_tests.hyperliquid_fixture import header,WALL
from market_data.market_files.hyperliquid_spot import instruments_from_spot_meta
from research.research_files.hyperliquid_v2_plan import SCHEMA,ResearchLimits
from research.research_files.hyperliquid_v2_channels import ResearchChannels
from research.research_files.hyperliquid_v2_evidence import code_manifest
from research.research_files.research_recording import digest
from replay.replay_files.hyperliquid_recording import HyperliquidRecording
from pair_selection.selector_files.research_selector_v2 import INDEPENDENCE,MISSINGNESS


def plan_fixture():
    h=header();cfg=h['config'];cfg['selector']['min_window_duration']=80.
    instruments=list(instruments_from_spot_meta(h['metadata'][0],'mainnet').values())
    return dict(schema=SCHEMA,id='SYNTHETIC_FIXED_HL',clock_domain_id='SYNTHETIC_SINGLE_OWNER',
        purpose='SYNTHETIC_TEST_ONLY',created_wall_ms=WALL-1000,preregistered=True,terminal_budget=True,
        instruments=[i.payload() for i in instruments],paper_config=cfg,research_limits=asdict(ResearchLimits()),
        windows=[dict(id=str(i),regime='A' if i%2==0 else 'B',start_wall_ms=WALL+i*100000,end_wall_ms=WALL+i*100000+90000) for i in range(3)],
        independent_blocks_assumption=INDEPENDENCE,missingness_assumption=MISSINGNESS,
        classification_registry={i.base_token_id:dict(nature='NATIVE_PROTOCOL_TOKEN',network='mainnet',
            evidence='SYNTHETIC_FIXTURE_IDENTITY_ONLY',checked_wall_ms=WALL-1000) for i in instruments},
        economic_policy=dict(roundtrip_fee_bps=8.,unwind_budget_bps=14.,latency_budget_bps=10.,minimum_margin_bps=10.,
            max_kish_concentration=.5,minimum_regime_median_bps=-10.,maximum_age_ms=900000),
        discovery=dict(metadata=h['metadata'],metadata_known_at_ms=WALL-1000,universe_policy=h['universe_policy']))


def record_fixture(root,plan=None,*,gap=False):
    plan=plan or plan_fixture();root=Path(root);root.mkdir(parents=True,exist_ok=True)
    anchor=dict(clock_domain_id=plan['clock_domain_id'],mono_ns=1000000000000,wall_ms=WALL)
    for window in plan['windows']:
        start=anchor['mono_ns']+(window['start_wall_ms']-WALL)*1000000
        end=anchor['mono_ns']+(window['end_wall_ms']-WALL)*1000000
        h=dict(schema='STARK_HL_RESEARCH_WINDOW_V1',plan_sha256=digest(plan),window=window,code_manifest=code_manifest(),
            start_ns=start,end_ns=end,clock_anchor=anchor,candles=header()['candles'],data_origin=plan['purpose'],
            candles_known_at_wall_ms={i['coin']:window['start_wall_ms'] for i in plan['instruments']})
        cap=HyperliquidRecording(root/window['id'],header=h);state=ResearchChannels(plan)
        for dt in range(0,90001,100):
            wall=window['start_wall_ms']+dt;ns=start+dt*1000000
            for i in plan['instruments']:
                coin=i['coin']
                if dt%200==0:
                    size=str(100+(dt//200%2)*10)
                    data=dict(coin=coin,time=wall,levels=[
                        [dict(px='99',sz=size,n=1),dict(px='98',sz='100',n=1)],
                        [dict(px='101',sz=size,n=1),dict(px='102',sz='100',n=1)]])
                    frames=[dict(channel='l2Book',data=data),dict(channel='bbo',data=dict(coin=coin,time=wall,
                        bbo=[dict(px='99',sz='100',n=1),dict(px='101',sz='100',n=1)]))]
                else:frames=[dict(channel='trades',data=[dict(coin=coin,time=wall,tid=dt*2+j,side=side,px='100',sz='1') for j,side in enumerate(('A','B'))])]
                for frame in frames:
                    frame.update(received_ms=ns//1000000,received_wall_ms=wall)
                    cap.append('frame',frame);state.frame(frame)
            if dt%500==0:
                rows=state.checkpoint(ns,wall)
                cap.append('checkpoint',dict(monotonic_ns=ns,wall_ms=wall,rows=rows))
        if gap:cap.append('frame',dict(channel='gap',data={},received_ms=end//1000000,received_wall_ms=window['end_wall_ms']))
        cap.append('seal',dict(status='COMPLETE',start_ns=start,end_ns=end,frames=state.frames,
            events=len(state.events),checkpoint_sha256=digest(state.checkpoints.summary())))
        cap.close()
    return plan
