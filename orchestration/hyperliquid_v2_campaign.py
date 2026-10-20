"""Full V2 authority -> existing one-OMS U1 Paper domain. No V1 fallback."""
from copy import deepcopy
from orchestration.hyperliquid_campaign import HyperliquidCampaign
from pair_selection.selector_files.hyperliquid_v2_selection import select_verified
from research.research_files.research_recording import digest


class HyperliquidV2Campaign(HyperliquidCampaign):
    def __init__(self,root,header,capture,*,research_root,plan):
        _,decision=select_verified(research_root,plan)
        if (header.get('v2_selection_sha256')!=digest(decision) or header.get('research_plan_sha256')!=digest(plan)
                or header['config']!=plan['paper_config']):raise ValueError('V2_DECISION_CONFIG_PROVENANCE_DIFFERS')
        origin='SYNTHETIC_TEST_ONLY' if plan['purpose']=='SYNTHETIC_TEST_ONLY' else 'HYPERLIQUID_PUBLIC_MAINNET_MARKET_DATA'
        if header.get('data_origin')!=origin:raise ValueError('V2_PAPER_ORIGIN_DIFFERS')
        self.v2_decision=decision
        super().__init__(root,header,capture)
        for r in decision['selection']:
            if r['symbol'] not in self.instruments or r['instrument']!=self.instruments[r['symbol']].payload():
                self.close_resources();raise ValueError('V2_DISCOVERY_IDENTITY_CHANGED')

    def select(self,frame):
        if self.selection is not None:raise ValueError('SHORTLIST_FROZEN_WITH_CAPITAL_NO_ROTATION')
        self.selection=deepcopy(self.v2_decision)
        age=frame['received_wall_ms']-self.selection['known_at_wall_ms']
        if not 0<=age<=self.selection['maximum_age_ms']:
            self.selection['ranking']=[];self.selection['admission_veto']='V2_EVIDENCE_FUTURE_OR_STALE'
        self._start_selection(frame)

    def report(self,*args,**kwargs):
        report=super().report(*args,**kwargs)
        report['selection_authority']='FULL_HL_RESEARCH_V2_BASED_QUALIFICATION'
        report['v2_operational']=False  # native shadow remains non-operational
        report['v2_based_selection_sha256']=digest(self.v2_decision)
        return report
