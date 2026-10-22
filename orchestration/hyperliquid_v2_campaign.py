"""Full V2 authority -> existing one-OMS U1 Paper domain. No V1 fallback."""
from copy import deepcopy
from orchestration.hyperliquid_campaign import HyperliquidCampaign
from pair_selection.selector_files.hyperliquid_v2_selection import select_verified,_economics
from common.research_encoding import digest
from common.source_clock import source_contract,RECEIPT_CAUSAL_CAPTURE


class HyperliquidV2Campaign(HyperliquidCampaign):
    def __init__(self,root,header,capture,*,research_root,plan):
        if source_contract(plan)==RECEIPT_CAUSAL_CAPTURE:
            raise ValueError('SOURCE_TIME_CAPTURE_REQUIRES_SEPARATE_PAPER_QUALIFICATION')
        evidence,decision=select_verified(research_root,plan)
        if type(header.get('l2_fast',False)) is not bool or header.get('l2_fast',False)!=plan.get('l2_fast',False):
            raise ValueError('V2_PAPER_FEED_DIFFERS_FROM_RESEARCH_PROFILE')
        if (header.get('v2_selection_sha256')!=digest(decision) or header.get('research_plan_sha256')!=digest(plan)
                or header['config']!=plan['paper_config']):raise ValueError('V2_DECISION_CONFIG_PROVENANCE_DIFFERS')
        origin='SYNTHETIC_TEST_ONLY' if plan['purpose']=='SYNTHETIC_TEST_ONLY' else 'HYPERLIQUID_PUBLIC_MAINNET_MARKET_DATA'
        if header.get('data_origin')!=origin:raise ValueError('V2_PAPER_ORIGIN_DIFFERS')
        self.v2_decision=decision
        self.v2_evidence=dict(shadow=evidence['shadow']);self.v2_plan=plan
        super().__init__(root,header,capture)
        for r in decision['selection']:
            if r['symbol'] not in self.instruments or r['instrument']!=self.instruments[r['symbol']].payload():
                self.close_resources();raise ValueError('V2_DISCOVERY_IDENTITY_CHANGED')

    def select(self,frame):
        if self.selection is not None:raise ValueError('SHORTLIST_FROZEN_WITH_CAPITAL_NO_ROTATION')
        self.selection=deepcopy(self.v2_decision)
        age=frame.get('processing_wall_ms',frame['received_wall_ms'])-self.selection['known_at_wall_ms']
        if not 0<=age<=self.selection['maximum_age_ms']:
            self.selection['ranking']=[];self.selection['admission_veto']='V2_EVIDENCE_FUTURE_OR_STALE'
        if self.selection['ranking']:
            receipt=self.header.get('qualification_receipt')
            from orchestration.hyperliquid_qualification import plan_profile_status
            if plan_profile_status(self.v2_plan,receipt)['status']!='PASS':
                self.selection['ranking']=[];self.selection['admission_veto']='V2_RESEARCH_OR_COST_PROFILE_NOT_QUALIFIED'
        self._start_selection(frame)

    def _allocated_budget_veto(self,coin,budget,frame):
        try:
            rows=[dict(candles=self.candles.get(coin,[]),known_at_wall_ms=frame.get('processing_wall_ms',frame['received_wall_ms']))]
            _economics(rows,self.v2_evidence['shadow'][coin],self.v2_plan,
                self.instruments[coin].payload(),allocated_budget=budget)
        except (ValueError,KeyError,TypeError,ArithmeticError) as error:return 'V2_ALLOCATED_CAPITAL_OR_CURRENT_U1:'+str(error)
        return None

    def report(self,*args,**kwargs):
        report=super().report(*args,**kwargs)
        report['selection_authority']='FULL_HL_RESEARCH_V2_BASED_QUALIFICATION'
        report['v2_operational']=False  # native shadow remains non-operational
        report['v2_based_selection_sha256']=digest(self.v2_decision)
        return report
