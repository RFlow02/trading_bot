"""MEXC documented exchangeInfo fields; no inference from prices or activity.

https://www.mexc.com/api-docs/spot-v3/market-data-endpoints/exchange-information
Docs checked 2026-10-17. The ST table says string but its example uses a boolean.
No title matching, scraping, network, or claim of complete delisting coverage.
"""
from collections.abc import Mapping


def session_veto(native, listing):
    """Only add a veto; preserve a native FAIL and all native evidence/reasons."""
    if listing is not None and listing["status"] == "PASS":
        return native
    return dict(status="FAIL" if native["status"] == "FAIL" or listing and listing["status"] == "FAIL" else "UNKNOWN",
                reasons=native["reasons"] + ["DISCOVERY_LISTING_RISK_NOT_CLEARED"]
                + ([] if listing is None else listing["reasons"]), evidence=dict(native=native, listing=listing))


def evaluate_listing(market):
    info = market.get("info") if isinstance(market, Mapping) else None
    info = info if isinstance(info, Mapping) else {}
    st = info.get("st")
    st = st if type(st) is bool else {"true": True, "false": False}.get(st) if type(st) is str else None
    status, side, allowed = info.get("status"), info.get("tradeSideType"), info.get("isSpotTradingAllowed")
    online = type(status) in (str, int) and status in ("1", 1)
    unrestricted = type(side) in (str, int) and side in ("1", 1)
    reasons = []
    if st is True:
        reasons.append("MEXC_ST_WARNING")
    if type(status) in (str, int) and status in ("2", "3", 2, 3):
        reasons.append("MEXC_PAUSED_OR_OFFLINE")
    if allowed is False:
        reasons.append("MEXC_SPOT_TRADING_RESTRICTED")
    if type(side) in (str, int) and side in ("2", "3", "4", 2, 3, 4):
        reasons.append("MEXC_SIDE_RESTRICTED")
    contradiction = ((market.get("active") is False and online) or
                     (market.get("active") is True and status in ("2", "3", 2, 3))) if isinstance(market, Mapping) else False
    if contradiction:
        reasons.append("LISTING_METADATA_CONTRADICTORY")
    unknown = []
    for name, known in (("ST", st is not None), ("STATUS", online or status in ("2", "3", 2, 3)),
                        ("SPOT_PERMISSION", type(allowed) is bool),
                        ("SIDE_PERMISSION", unrestricted or side in ("2", "3", "4", 2, 3, 4))):
        if not known:
            unknown.append("LISTING_" + name + "_UNKNOWN")
    # exchangeInfo is not a complete, timestamped announcement feed.
    unknown.append("ANNOUNCED_DELISTING_COVERAGE_UNKNOWN")
    return dict(status="FAIL" if reasons else "UNKNOWN", reasons=reasons+unknown,
                observation_allowed=not reasons, st_status="UNKNOWN" if st is None else "ST" if st else "NOT_ST_REPORTED",
                evidence={k: info.get(k) for k in ("symbol", "st", "status", "isSpotTradingAllowed", "tradeSideType")},
                source="SAVED_EXCHANGE_INFO_METADATA", announced_delisting_status="UNKNOWN",
                semantics="NO_SAFE_LISTING_CLAIM; UNKNOWN_IS_NOT_SESSION_ELIGIBILITY")
