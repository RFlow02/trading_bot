"""Public evidence acquisition only; no discovery decisions or cache policy."""

from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import math
import os
from pathlib import Path
import tempfile

import ccxt

from market_data.market_files.mexc_client import fetch_mexc_api_symbols
from market_data.market_files.validated_mexc import ValidatedMexc, CCXT_VERSION, SOURCE_PINS
from pair_selection.selector_files.market_history import market_history_configuration
from research.discovery_manager import prescreen_artifact
from research.research_files.discovery_state import encoded, read_artifact, stamp, utc
from research.run_pair_selection import git_head, require_validated_public_exchange

EXPORTER_VERSION = "DISCOVERY_INPUT_EXPORTER_V1"
UNIVERSE_SOURCE = "validated_mexc_public_universe_v1"
HISTORY_SOURCE = "validated_mexc_public_history_v1"


def create_public_exchange():
    # ValidatedMexc verifies the installed version/source pins in its constructor.
    return ValidatedMexc({"newUpdates": True, "enableRateLimit": True,
                          "options": {"defaultType": "spot", "maxRetriesOnFailure": 0}})


def require_public_exchange(exchange):
    require_validated_public_exchange(exchange)
    if exchange.enableRateLimit is not True:
        raise ValueError("exporter requires enableRateLimit=True")
    if exchange.options.get("maxRetriesOnFailure", 0) != 0:
        raise ValueError("exporter requires no automatic transport retries")


def metadata(source, now):
    revision = git_head()
    return {"artifact_schema_version": 1, "generated_at_utc": stamp(now),
            "source_id": source, "source_version": {"exporter_version": EXPORTER_VERSION,
                                                       "git_head": revision},
            "git_head": revision, "ccxt_version": CCXT_VERSION,
            "validated_mexc_adapter": "market_data.market_files.validated_mexc.ValidatedMexc",
            "source_pins": dict(SOURCE_PINS)}


def structural_markets(markets):
    """Project only Gate 0/CCXT identity fields; never export arbitrary raw info."""
    if type(markets) is not dict:
        raise ValueError("markets must be a mapping")
    result = {}
    for symbol, market in sorted(markets.items()):
        if type(symbol) is not str or not symbol or type(market) is not dict:
            raise ValueError("malformed market symbol/record")
        if market.get("symbol", symbol) != symbol:
            raise ValueError(f"market symbol disagrees with mapping identity: {symbol}")
        if any(type(market.get(key)) is not str or not market[key] for key in ("id", "base", "quote")):
            raise ValueError(f"missing/malformed market identity: {symbol}")
        if any(market.get(key) is not None and type(market[key]) is not bool for key in ("spot", "active")):
            raise ValueError(f"invalid structural capability: {symbol}")
        info = market.get("info")
        if info is not None and type(info) is not dict:
            raise ValueError(f"malformed market info: {symbol}")
        order_types = (info or {}).get("orderTypes")
        order_types = [] if order_types is None else order_types
        if type(order_types) is not list or any(type(value) is not str or not value for value in order_types):
            raise ValueError(f"invalid orderTypes: {symbol}")
        result[symbol] = {"symbol": symbol, "id": market["id"], "base": market["base"],
            "quote": market["quote"], "spot": market.get("spot"), "active": market.get("active"),
            "info": {"orderTypes": list(order_types)}}
    return result


def validate_output(path):
    path = Path(path).absolute()
    state = Path(__file__).resolve().parents[1] / "state"
    if path.suffix.lower() != ".json" or path.name.lower() in ("exploration_registry.jsonl", "market_universe_cache.json") or path.resolve().is_relative_to(state):
        raise ValueError("output must be a separate .json acquisition artifact outside research/state")
    if os.path.lexists(path):
        raise ValueError(f"output already exists; choose a new artifact path: {path}")
    return path


def write_snapshot(path, artifact):
    """Publish a complete fsynced file atomically and exclusively, including races."""
    path = validate_output(path)
    data = encoded(artifact)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp", delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        # Same-directory hard link atomically publishes the finished inode and
        # fails if any file appeared at the target since preflight. No overwrite.
        os.link(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return {"artifact_path": str(path.resolve()), "sha256": hashlib.sha256(data).hexdigest()}


async def export_universe(output, now=None, *, exchange=None):
    """Two existing public acquisition operations, then a structural snapshot."""
    try:
        output, now = validate_output(output), utc(now)
        if exchange is None:
            exchange = create_public_exchange()
        require_public_exchange(exchange)
        raw_markets = await exchange.load_markets()
        api_symbols = await fetch_mexc_api_symbols(exchange)
        markets = structural_markets(raw_markets)
        if any(type(value) is not str or not value for value in api_symbols):
            raise ValueError("invalid public API symbol IDs")
        available = {key: sum(market.get(key) is not None for market in raw_markets.values())
                     for key in ("id", "base", "quote", "spot", "active")}
        available["info.orderTypes"] = sum((market.get("info") or {}).get("orderTypes") is not None
                                          for market in raw_markets.values())
        artifact = {**metadata(UNIVERSE_SOURCE, now), "markets": markets, "api_symbols": sorted(api_symbols)}
        identity = write_snapshot(output, artifact)
        return {**identity, "markets_loaded": len(markets), "api_symbols_loaded": len(api_symbols),
                "structural_fields_available": available, "generated_at_utc": artifact["generated_at_utc"],
                "source_version": artifact["source_version"]}
    finally:
        if exchange is not None:
            await exchange.close()


def history_inputs(universe_path, *, prescreen=None, symbols=None):
    if (prescreen is None) == (symbols is None):
        raise ValueError("choose exactly one of prescreen or explicit symbols")
    universe, universe_identity = read_artifact(universe_path)
    schema = universe.get("artifact_schema_version", 1)
    if type(universe.get("source_id")) is not str or not universe["source_id"] or type(universe.get("api_symbols")) is not list or type(schema) is not int or schema != 1:
        raise ValueError("malformed universe artifact")
    utc(universe["generated_at_utc"])
    if any(type(value) is not str or not value for value in universe["api_symbols"]):
        raise ValueError("malformed universe API symbol IDs")
    markets = structural_markets(universe.get("markets"))
    provenance = {"universe_snapshot": universe_identity}
    if prescreen is not None:
        rows, identity, _ = prescreen_artifact(prescreen)
        document, current_identity = read_artifact(prescreen)
        if current_identity["sha256"] != identity["sha256"]:
            raise ValueError("prescreen changed during input validation")
        selector = document["metadata"]
        provenance["prescreen_artifact"] = {**identity, "selector_format": selector["format"],
            "selector_source_id": selector["entrypoint"], "selector_git_head": selector.get("git_head"),
            "selector_utc_start": selector.get("utc_start"), "selector_utc_end": selector.get("utc_end")}
        symbols = [row["symbol"] for row in rows]
    else:
        provenance["explicit_symbols"] = list(symbols)
    if not isinstance(symbols, (list, tuple)) or any(type(symbol) is not str or not symbol for symbol in symbols) or len(set(symbols)) != len(symbols):
        raise ValueError("invalid/duplicate history symbols")
    selected = {}
    for symbol in symbols:
        if symbol not in markets:
            raise ValueError(f"symbol absent from universe snapshot: {symbol}")
        if markets[symbol]["spot"] is not True:
            raise ValueError(f"history requires explicit spot capability: {symbol}")
        selected[symbol] = {**markets[symbol], "type": "spot"}
    return selected, provenance


async def fetch_market_history_candles(exchange, symbol, configuration):
    """Mirror the frozen selector request; return canonical candles, no evaluation."""
    if not callable(getattr(exchange, "fetch_ohlcv", None)) or not exchange.has.get("fetchOHLCV"):
        raise ValueError("owned exchange does not support public fetch_ohlcv")
    return await exchange.fetch_ohlcv(symbol, timeframe=configuration["request_timeframe"],
        since=configuration["request_since_ms"], limit=configuration["request_limit"],
        params={"endTime": configuration["request_end_time_ms"], "paginate": False})


def canonical_candles(candles):
    if type(candles) not in (list, tuple) or not candles:
        raise ValueError("empty or non-sequence OHLCV response")
    result = []
    for index, row in enumerate(candles):
        if type(row) not in (list, tuple) or len(row) != 6:
            raise ValueError(f"malformed candle at index {index}: expected six OHLCV columns")
        try:
            finite = all(type(value) in (int, float) and math.isfinite(value) for value in row)
        except OverflowError:
            finite = False
        if not finite or row[0] <= 0 or int(row[0]) != row[0]:
            raise ValueError(f"malformed candle at index {index}: noncanonical/nonfinite OHLCV values")
        result.append(list(row))  # Preserve order, numeric values and timestamp units.
    return result


async def export_history(output, universe_snapshot, min_market_history_days, now=None,
                         *, prescreen=None, symbols=None, exchange=None):
    try:
        output = validate_output(output)
        now = utc(now)
        reference_ms = int(now.timestamp() * 1000)
        seconds, remainder = divmod(reference_ms, 1000)
        now = datetime.fromtimestamp(seconds, timezone.utc).replace(microsecond=remainder * 1000)
        configuration = market_history_configuration(reference_ms, min_market_history_days)
        markets, provenance = history_inputs(universe_snapshot, prescreen=prescreen, symbols=symbols)
        if exchange is None:
            exchange = create_public_exchange()
        require_public_exchange(exchange)
        # CCXT's pinned spot fetch_ohlcv loads markets only when markets is None.
        # Seed its normal indexes from saved identities, without metadata requests.
        exchange.set_markets(deepcopy(markets))
        records, requests = [], 0
        for symbol, market in markets.items():
            requests += 1
            try:
                candles = await fetch_market_history_candles(exchange, symbol, configuration)
            except (ccxt.BaseError, OSError) as error:
                candles, failure = [], f"public OHLCV request failed: {type(error).__name__}: {error}"
            else:
                try:
                    candles = canonical_candles(candles)
                    failure = None
                except ValueError as error:
                    candles, failure = [], str(error)
            records.append({"symbol": symbol, "market_id": market["id"],
                "requested_history_days": min_market_history_days,
                "acquisition_status": "UNAVAILABLE" if failure else "SUCCESS",
                "failure_reason": failure, "candles": candles})
        artifact = {**metadata(HISTORY_SOURCE, now), "reference_time_ms": reference_ms,
                    "request_configuration": configuration, **provenance, "records": records}
        identity = write_snapshot(output, artifact)
        successes = sum(row["acquisition_status"] == "SUCCESS" for row in records)
        return {**identity, "requested_symbols": list(markets), "successful_acquisitions": successes,
                "unavailable_acquisitions": len(records) - successes, "total_public_ohlcv_requests": requests,
                "requested_history_days": min_market_history_days, "reference_time_ms": reference_ms,
                "generated_at_utc": artifact["generated_at_utc"]}
    finally:
        if exchange is not None:
            await exchange.close()
