"""Typed, immutable Research timing contracts; no operational Risk overrides."""
from dataclasses import dataclass,asdict,fields,replace
import json
from common.research_encoding import digest

SCHEMA='STARK_TEMPORAL_CONFIGURATION_V1'
MAX_NS=(1<<63)-1
ESTIMANDS=('FIXED_HORIZON','FIRST_OBSERVED_AFTER_HORIZON','ADAPTIVE_TOLERANCE')


def strict_json(text):
    """Reject duplicate keys/nonfinite literals before typed schema validation."""
    if len(text.encode('utf-8'))>1024*1024:raise ValueError('TEMPORAL_CONFIGURATION_BYTE_BUDGET')
    def pairs(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('TEMPORAL_DUPLICATE_JSON_KEY:'+key)
            result[key]=value
        return result
    def constant(value):raise ValueError('TEMPORAL_NONFINITE_JSON_LITERAL:'+value)
    return json.loads(text,object_pairs_hook=pairs,parse_constant=constant)


def integer(value,name,minimum=0,maximum=MAX_NS):
    if type(value) is not int or not minimum<=value<=maximum:raise ValueError(name+': exact bounded integer required')
    return value


def _strict(cls,payload):
    if type(payload) is not dict or set(payload)-{f.name for f in fields(cls)}:raise ValueError(cls.__name__+': unknown fields or invalid mapping')
    return cls(**payload)


@dataclass(frozen=True,slots=True)
class CadenceConfig:
    window:int=64
    warmup:int=8
    stabilization:int=3
    quantile_num:int=9
    quantile_den:int=10
    lag_factor_num:int=1
    lag_factor_den:int=1
    entry_factor_num:int=1
    entry_factor_den:int=1
    jitter_factor_num:int=2
    jitter_factor_den:int=1
    min_lag_ns:int=50_000_000
    max_lag_ns:int=2_000_000_000
    min_entry_ns:int=50_000_000
    max_entry_ns:int=2_000_000_000
    max_silence_ns:int=10_000_000_000
    burst_ns:int=1_000_000
    regime_factor:int=3
    regime_samples:int=3

    def __post_init__(self):
        for f in fields(self):integer(getattr(self,f.name),f.name,0)
        if not 4<=self.window<=1024 or not 2<=self.warmup<=self.window:raise ValueError('bounded cadence window/warmup required')
        if self.warmup+self.stabilization>self.window or self.stabilization<1:raise ValueError('stabilization must fit cadence history')
        if not 1<=self.quantile_num<=self.quantile_den<=1000:raise ValueError('rational quantile in (0,1] required')
        for prefix in ('lag','entry','jitter'):
            if not 1<=getattr(self,prefix+'_factor_den')<=1000 or getattr(self,prefix+'_factor_num')>10000:raise ValueError('bounded rational factor required')
        if not 0<self.min_lag_ns<=self.max_lag_ns<=self.max_silence_ns:raise ValueError('bounded adaptive lag required')
        if not 0<self.min_entry_ns<=self.max_entry_ns<=self.max_silence_ns:raise ValueError('bounded adaptive entry age required')
        if self.regime_factor<2 or not 2<=self.regime_samples or 2*self.regime_samples>self.window:raise ValueError('robust regime groups required')
        if self.burst_ns>=self.max_silence_ns:raise ValueError('burst threshold must precede silence limit')


@dataclass(frozen=True,slots=True)
class StatisticsConfig:
    block_ns:int=10_000_000_000
    min_blocks:int=20
    max_blocks:int=4096
    missing_num:int=1
    missing_den:int=5
    coverage_num:int=4
    coverage_den:int=5
    family_alpha_num:int=1
    family_alpha_den:int=20
    lag_bands_ns:tuple=(50_000_000,250_000_000,1_000_000_000,5_000_000_000)

    def __post_init__(self):
        for f in fields(self):
            if f.name!='lag_bands_ns':integer(getattr(self,f.name),f.name,0 if f.name=='missing_num' else 1)
        if not self.min_blocks<=self.max_blocks<=4096:raise ValueError('statistical block budget required')
        if not 0<=self.missing_num<self.missing_den or not 0<self.coverage_num<=self.coverage_den or not 0<self.family_alpha_num<self.family_alpha_den:
            raise ValueError('nonvacuous rational statistical threshold required')
        if max(self.missing_den,self.coverage_den,self.family_alpha_den)>1000000:raise ValueError('bounded rational denominators required')
        if type(self.lag_bands_ns) is not tuple or not self.lag_bands_ns or len(self.lag_bands_ns)>32:raise ValueError('immutable bounded lag bands required')
        for v in self.lag_bands_ns:integer(v,'lag band',1)
        if tuple(sorted(set(self.lag_bands_ns)))!=self.lag_bands_ns:raise ValueError('strictly increasing lag bands required')


@dataclass(frozen=True,slots=True)
class TemporalConfig:
    schema:str=SCHEMA
    profile_id:str='FIXED_1S_5S_250MS_V1'
    estimand:str='FIXED_HORIZON'
    horizons_ns:tuple=(1_000_000_000,5_000_000_000)
    entry_max_age_ns:int=250_000_000
    future_max_lag_ns:int=250_000_000
    first_observed_max_wait_ns:int=30_000_000_000
    source_freshness_ns:int=8_000_000_000
    clock_tolerance_ns:int=0
    entry_age_clock:str='SOURCE'
    strict_source_before:bool=True
    max_horizon_ns:int=86_400_000_000_000
    max_events:int=200000
    max_references:int=20000
    max_results:int=100000
    max_streams:int=64
    max_output_bytes:int=64*1024*1024
    cadence:CadenceConfig=CadenceConfig()
    statistics:StatisticsConfig=StatisticsConfig()
    declared_overrides:tuple=()

    def __post_init__(self):
        if self.schema!=SCHEMA or self.estimand not in ESTIMANDS:raise ValueError('unsupported temporal schema/estimand')
        if type(self.profile_id) is not str or not 1<=len(self.profile_id)<=128:raise ValueError('named temporal profile required')
        if self.entry_age_clock not in ('SOURCE','RECEIVE') or type(self.strict_source_before) is not bool:raise ValueError('explicit entry clock/strictness required')
        if type(self.horizons_ns) is not tuple or not 1<=len(self.horizons_ns)<=64:raise ValueError('immutable 1..64 horizons required')
        integer(self.max_horizon_ns,'max horizon',1)
        for horizon in self.horizons_ns:integer(horizon,'horizon',1,self.max_horizon_ns)
        if tuple(sorted(set(self.horizons_ns)))!=self.horizons_ns:raise ValueError('unique increasing horizons required')
        for name in ('entry_max_age_ns','future_max_lag_ns','first_observed_max_wait_ns','source_freshness_ns'):integer(getattr(self,name),name,0)
        if not self.source_freshness_ns or not self.first_observed_max_wait_ns:raise ValueError('positive freshness/first-observed budget required')
        integer(self.clock_tolerance_ns,'clock tolerance',0,self.source_freshness_ns)
        for name,cap in (('max_events',1000000),('max_references',100000),('max_results',1000000),('max_streams',1024),('max_output_bytes',512*1024*1024)):
            integer(getattr(self,name),name,1,cap)
        if not isinstance(self.cadence,CadenceConfig) or not isinstance(self.statistics,StatisticsConfig):raise ValueError('typed cadence/statistics required')
        if type(self.declared_overrides) is not tuple or any(type(v) is not str for v in self.declared_overrides):raise ValueError('immutable declared overrides required')

    def payload(self):return json.loads(json.dumps(asdict(self),allow_nan=False))

    @property
    def sha256(self):return digest(self.payload())

    @classmethod
    def from_payload(cls,payload,*,overrides=None):
        if type(payload) is not dict:raise ValueError('temporal configuration mapping required')
        data=json.loads(json.dumps(payload,allow_nan=False))
        if overrides is not None:
            if type(overrides) is not dict or 'schema' in overrides or 'declared_overrides' in overrides:raise ValueError('explicit behavioral overrides only')
            data.update(overrides)
            data['declared_overrides']=[k+'='+json.dumps(v,sort_keys=True,separators=(',',':')) for k,v in sorted(overrides.items())]
        for key,typ in (('cadence',CadenceConfig),('statistics',StatisticsConfig)):
            if key in data:
                if key=='statistics' and type(data[key]) is dict and 'lag_bands_ns' in data[key]:data[key]['lag_bands_ns']=tuple(data[key]['lag_bands_ns'])
                data[key]=_strict(typ,data[key])
        for key in ('horizons_ns','declared_overrides'):
            if key in data:
                if type(data[key]) not in (list,tuple):raise ValueError('sequence required: '+key)
                data[key]=tuple(data[key])
        return _strict(cls,data)


@dataclass(frozen=True,slots=True)
class ConfigurationBinding:
    """Hashes identify existing domain contracts; no authority to alter them."""
    research:TemporalConfig
    venue:str
    instruments:tuple
    source_manifest_sha256:str
    strategy_sha256:str
    risk_sha256:str
    execution_sha256:str

    def __post_init__(self):
        if not isinstance(self.research,TemporalConfig) or type(self.venue) is not str or not self.venue or type(self.instruments) is not tuple or not self.instruments:raise ValueError('explicit immutable research identity required')
        if any(type(v) is not str or not v for v in self.instruments) or len(set(self.instruments))!=len(self.instruments):raise ValueError('unique exact instrument identities required')
        for name in ('source_manifest_sha256','strategy_sha256','risk_sha256','execution_sha256'):
            value=getattr(self,name)
            if type(value) is not str or len(value)!=64 or any(c not in '0123456789abcdef' for c in value):raise ValueError('canonical domain hash required: '+name)

    def payload(self):
        return dict(schema='STARK_EFFECTIVE_RESEARCH_CONFIGURATION_V1',research=self.research.payload(),
            venue=self.venue,instruments=list(self.instruments),source_manifest_sha256=self.source_manifest_sha256,
            strategy_sha256=self.strategy_sha256,risk_sha256=self.risk_sha256,execution_sha256=self.execution_sha256)

    @property
    def sha256(self):return digest(self.payload())
