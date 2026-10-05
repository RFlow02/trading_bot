"""Clean public schema-2 capture; no injected faults or fidelity campaign."""

import argparse
import asyncio
from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import time

from market_data.market_files.book_integrity import BookValidity, RecoveryPolicy
from market_data.market_files.mexc_stream_supervisor import MexcStreamSupervisor
from market_data.market_files.validated_mexc import CCXT_VERSION, SOURCE_PINS
from replay.replay_files.validated_market_models import BookRecordSettings
from replay.replay_files.validated_market_recorder import ValidatedMarketRecorder


def selected_policies(recovery_policy, transport_recovery_policy=None):
    policy = RecoveryPolicy(recovery_policy)
    book = RecoveryPolicy.SYMBOL_INVALIDATE_RESEED if policy is RecoveryPolicy.SYMBOL_INVALIDATE_RESEED else RecoveryPolicy.FAIL_STOP
    transport = RecoveryPolicy(transport_recovery_policy) if transport_recovery_policy is not None else (
        RecoveryPolicy.SHARED_EXCHANGE_RESEED if policy is RecoveryPolicy.SHARED_EXCHANGE_RESEED else RecoveryPolicy.FAIL_STOP)
    if transport not in (RecoveryPolicy.FAIL_STOP, RecoveryPolicy.SHARED_EXCHANGE_RESEED):
        raise ValueError('transport policy must have shared scope')
    return book, transport


def capture_summary_path(output):
    output = Path(output)
    return output.with_name(output.name.removesuffix('.raw.jsonl') + '.summary.json')


async def capture_validated_market(*, symbols, duration_seconds, output,
                                   book_policy=RecoveryPolicy.FAIL_STOP,
                                   transport_policy=RecoveryPolicy.FAIL_STOP,
                                   settings=BookRecordSettings(), exchange_factory=None,
                                   startup_timeout_seconds=90):
    """Own supervisor/recorder; stop the capture on terminal failure or recorder loss.

    Duration starts after the initial ACTIVE gate. Opt-in recovery may leave
    explicit gaps; a completed receive window does not imply continuous data.
    The injected factory is for deterministic public-I/O fixtures only.
    """
    if type(duration_seconds) not in (int, float) or not math.isfinite(duration_seconds) or duration_seconds <= 0:
        raise ValueError('duration_seconds must be finite and positive')
    symbols = tuple(symbols)
    output = Path(output)
    summary_path = capture_summary_path(output)
    if output.exists() or summary_path.exists():
        raise FileExistsError('capture output or summary already exists; choose a new output')
    owner = MexcStreamSupervisor(symbols, book_policy=book_policy, transport_policy=transport_policy,
                                 exchange_factory=exchange_factory, startup_timeout_seconds=startup_timeout_seconds)
    recorder = ValidatedMarketRecorder(output, symbols, owner.book_supervisor, settings=settings)
    owner.recorder = recorder
    started = time.monotonic()
    receive_started = receive_finished = None
    reason, error = 'DURATION_REACHED', None
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        await recorder.start()
        await owner.start()
        await owner.wait_active()
        receive_started = time.monotonic()
        deadline = receive_started + duration_seconds
        while time.monotonic() < deadline:
            health = recorder.health
            if health.writer_failure or health.dropped_event_count or health.rejected_event_count:
                reason = 'WRITER_FAILURE' if health.writer_failure else 'RECORDER_DATA_LOSS'
                error = health.writer_failure or health.last_rejection or 'recorder dropped events'
                recorder.mark_incomplete(reason)
                break
            stopped = [s for s in symbols if owner.book_supervisor.books[s].state is BookValidity.FAIL_STOP]
            if stopped:
                reason, error = 'FAIL_STOP', 'terminal market-data failure: ' + ', '.join(stopped)
                recorder.mark_incomplete(error)
                break
            # Public capture does not consume strategy fill proxies; recorder owns trades.
            for stream in owner.streams.values():
                stream['trade_events'].clear()
            await asyncio.sleep(min(.05, max(0, deadline - time.monotonic())))
    except asyncio.CancelledError:
        reason, error = 'INTERRUPTED', 'capture interrupted; recorded prefix is incomplete'
        recorder.mark_incomplete(error)
    except Exception as exception:
        reason, error = 'CAPTURE_ERROR', f'{type(exception).__name__}: {exception}'
        recorder.mark_incomplete(error)
    finally:
        receive_finished = time.monotonic()
        # Check once more before stopping tasks so a boundary failure cannot look clean.
        if reason == 'DURATION_REACHED' and any(s.state is BookValidity.FAIL_STOP for s in owner.book_supervisor.books.values()):
            reason, error = 'FAIL_STOP', 'terminal market-data failure at receive-window boundary'
            recorder.mark_incomplete(error)
        await owner.close()
        await recorder.close(reason)
    health = recorder.health
    if not error and (health.writer_failure or health.dropped_event_count or health.rejected_event_count or owner.errors):
        reason = 'WRITER_FAILURE' if health.writer_failure else 'CAPTURE_ERROR'
        error = health.writer_failure or health.last_rejection or '; '.join(owner.errors) or 'recorder data loss'
    root = Path(__file__).resolve().parents[1]
    source_files = ('market_data/market_files/validated_mexc.py', 'market_data/market_files/book_integrity.py',
                    'market_data/market_files/mexc_stream_supervisor.py', 'replay/replay_files/validated_market_recorder.py',
                    'research/run_mexc_validated_capture.py')
    result = dict(format='MEXC_VALIDATED_CAPTURE_V1', schema_version=2, session_id=recorder.session_id,
        output=str(output), summary_output=str(summary_path), symbols=list(symbols),
        requested_duration_seconds=duration_seconds, elapsed_seconds=time.monotonic()-started,
        receive_window_seconds=receive_finished-receive_started if receive_started is not None else 0,
        status='FAILED' if error else 'COMPLETE' if health.complete else 'COMPLETED_WITH_DATA_GAPS',
        close_reason=reason, error=error, recorder_health=asdict(health), record_counts=recorder.record_counts,
        max_queue_backlog=recorder.max_queue_backlog, blocked_invalid_records=recorder.blocked_record_count,
        recorded_levels=recorder.recorded_levels, record_band_bps=settings.band_bps,
        record_max_levels_per_side=settings.max_levels_per_side, record_truncated=False,
        book_policy=owner.book_supervisor.book_policy.value, transport_policy=owner.book_supervisor.transport_policy.value,
        book_source='ccxt_mexc_toversion_deep_v1', bootstrap_depth_levels=2000,
        bootstrap_requests=sum(e.snapshot_request_count for e in owner.contexts),
        final_states={s:dict(state=v.state.value, book_lineage_id=v.book_lineage_id,
                            transport_generation=v.transport_generation) for s,v in owner.book_supervisor.books.items()},
        recovery_attempts={k:v.total_attempts for k,v in owner.breakers.items()},
        breaker_trips={k:v.trips for k,v in owner.breakers.items()}, errors=owner.errors,
        provenance=dict(ccxt_version=CCXT_VERSION, installed_source_sha256=SOURCE_PINS,
            repository_source_sha256={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in source_files}))
    summary_path.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    return result


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description='Clean MEXC public schema-2 capture; default FAIL_STOP, no injected faults or periodic REST checks.')
    parser.add_argument('--symbols', nargs='+', required=True)
    parser.add_argument('--duration-seconds', type=float, default=3600)
    parser.add_argument('--recovery-policy', choices=[p.value for p in RecoveryPolicy], default='FAIL_STOP')
    parser.add_argument('--transport-recovery-policy', choices=['FAIL_STOP', 'SHARED_EXCHANGE_RESEED'], default=None)
    parser.add_argument('--record-band-bps', type=float, default=100)
    parser.add_argument('--record-max-levels-per-side', type=int, default=5000)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        if not math.isfinite(args.duration_seconds) or args.duration_seconds <= 0:
            raise ValueError('positive finite duration required')
        if len(set(args.symbols)) != len(args.symbols) or any(not s.strip() for s in args.symbols):
            raise ValueError('distinct nonempty symbols required')
        args.settings = BookRecordSettings(args.record_band_bps, args.record_max_levels_per_side)
        args.book_policy, args.transport_policy = selected_policies(args.recovery_policy, args.transport_recovery_policy)
    except ValueError as error:
        parser.error(str(error))
    return args


def main(argv=None):
    args = parse_args(argv)
    try:
        result = asyncio.run(capture_validated_market(symbols=args.symbols, duration_seconds=args.duration_seconds,
            output=args.output, book_policy=args.book_policy, transport_policy=args.transport_policy, settings=args.settings))
    except (ValueError, OSError) as error:
        print(str(error))
        return 2
    print(json.dumps(dict(status=result['status'], summary=result['summary_output'], error=result['error']), indent=2))
    return 130 if result['close_reason']=='INTERRUPTED' else 1 if result['error'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
