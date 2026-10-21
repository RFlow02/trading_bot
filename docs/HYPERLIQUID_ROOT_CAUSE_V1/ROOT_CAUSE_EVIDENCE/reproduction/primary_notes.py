from pathlib import Path
import json,datetime
root=Path(__file__).resolve().parent
notes=dict(checked_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),method='Official pages read via web connector; no full-page archive asserted',sources=[
dict(url='https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/info-endpoint',claims=['L2 at most20 levels','nSigFigs2/3/4/5/null','mantissa1/2/5 only with5'],not_established=['Constituent intervals','Directional rounding','spread semantics','API schema version field']),
dict(url='https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/api/websocket/subscriptions',claims=['Snapshot L2,slow20/fast5','BBO sent upon change on a block','trade global identity time/coin/tid'],not_established=['Maximum BBO publication interval','Complete depth outside published levels','Extra spread contract']),
dict(url='https://raw.githubusercontent.com/hyperliquid-dex/hyperliquid-python-sdk/master/hyperliquid/utils/types.py',claims=['Typed L2BookData core keys coin/levels/time; spread not documented in this declaration'],not_established=['Absence of spread on actual API','Server protocol version']),
dict(url='https://hyperliquid.gitbook.io/hyperliquid-docs/for-developers/nodes/l1-data-schemas',claims=['L4 full order information from state; apply statuses as streaming checkpoint alternative'],not_established=['This workstation qualifies a node','Node reconstruction correctness without separate tests']),
dict(url='https://raw.githubusercontent.com/hyperliquid-dex/node/main/README.md',claims=['Non-validator recommended16vCPU/128GB RAM/500GB SSD; Ubuntu24.04 support','compute-l4-snapshots and raw book diff output documented'],not_established=['Public l2Book pagination beyond20','Node budget approved here'])],
not_used_as_authority='Third-party SDK/docs found in search are not treated as an official bucket/spread contract',
wire_evidence='24 archived and4 new aggregate responses from official API contain spread; raw bytes and request hashes retained',
limitations='Web pages are mutable. Notes document observed documentation, not an immutable issuer attestation or complete negative proof about all undocumented endpoints.')
(root/'analysis/PRIMARY_SOURCE_NOTES.json').write_text(json.dumps(notes,indent=2),encoding='utf-8')
