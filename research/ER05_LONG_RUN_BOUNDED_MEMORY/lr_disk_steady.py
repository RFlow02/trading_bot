"""D-LR-10 S9: disk steady state of archive + retention over consecutive segmented sessions.

Each session (flat, 1800 cycles, sealed segments) is verified by the bounded streaming
verifier, archived losslessly with its outcome, summarized permanently; then retention runs.
Time is simulated (one session = one day) and the detail window is shortened to `--window-days`
for this synthetic plan only. After `window` sessions the detail level must stop growing:
the bytes deleted per session equal the bytes archived per session, within the budget.
The session journals stay in their session domains (out of phase 1) and are reported apart.

Usage: python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_disk_steady --output DIR --metadata FILE
       [--sessions 6 --window-days 3 --segment-frames 500]
"""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
from unittest.mock import patch

from recovery.recovery_files import evidence_archive
from recovery.recovery_files.evidence_archive import (
    apply_retention, archive_closed_session, detail_bytes, plan_retention, write_permanent_summary)
from recovery.recovery_files.evidence_segments import DEFAULT_POLICY
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run


def size(paths):
    return sum(p.stat().st_size for p in paths if p.is_file())


def steady_report(rows, window):
    """Steady state: after the window every session deletes the oldest session's detail, and the detail held
    never exceeds window x the largest per-session archive (compressed sizes vary by a few KB)."""
    steady, bound = rows[window:], window * max(r["archived_bytes"] for r in rows)
    return dict(rows=rows, window_days=window, detail_bound_bytes=bound,
                detail_bytes_after_window=[r["detail_bytes"] for r in steady],
                steady=bool(steady) and all(r["detail_bytes"] <= bound and r["deleted_bytes"] == rows[i]["archived_bytes"]
                                            for i, r in enumerate(steady)),
                journal_bytes_total=sum(r["journal_bytes"] for r in rows))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    parser.add_argument("--metadata", required=True)
    parser.add_argument("--sessions", type=int, default=6)
    parser.add_argument("--window-days", type=int, default=3)
    parser.add_argument("--segment-frames", type=int, default=500)
    args = parser.parse_args()
    output = Path(args.output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    metadata = json.loads(Path(args.metadata).read_bytes())
    metadata = metadata.get("markets", metadata).get("ETH/USDT", metadata)
    archive_root, start = output / "archive", datetime(2026, 1, 1, tzinfo=timezone.utc)
    window, rows = timedelta(days=args.window_days), []
    for day in range(args.sessions):
        now = start + timedelta(days=day)
        out = output / f"session_{day:02d}"
        with offline_only():
            result = run(out, metadata, duration=1800, scenario="flat", progressive=True, trade_id_store=True,
                         segments=dict(DEFAULT_POLICY, max_frames=args.segment_frames))
        journal = next((out / "recovery").glob("session-*/journal.sqlite3"))
        with patch.object(evidence_archive, "_now", lambda: now):
            archive = archive_closed_session(out, journal, archive_root, verification=result["evidence"])
            write_permanent_summary(archive, summary=dict(cycles=result["summary"]["completed_cycles"],
                                                           halt=result["summary"]["halt"]), retained_days=args.window_days)
            plan = plan_retention(archive_root, now=now, window=window)
            deleted = apply_retention(archive_root, plan, now=now, window=window)
        row = dict(day=day, halt=result["summary"]["halt"], evidence=result["evidence"]["status"],
                   sealed=result["segments"]["sealed"], outcome=archive.index["outcome"],
                   archived_bytes=sum(d["archive_bytes"] for d in archive.index["detail"].values()),
                   deleted_files=len(deleted), deleted_bytes=sum(e["bytes"] for e in deleted),
                   detail_bytes=detail_bytes(archive_root),
                   permanent_bytes=size(p for p in archive_root.rglob("*") if p.suffix != ".xz"),
                   operational_segment_bytes=size(out.glob("*-0*.ndjson")),
                   journal_bytes=size(journal.parent.glob("journal.sqlite3*")))
        rows.append(row)
        print(json.dumps(row), flush=True)
    report = steady_report(rows, args.window_days)
    report.update(sessions=args.sessions,
                  all_final=all(r["outcome"] == "SESSION_VERIFIED_FINAL" for r in rows),
                  operational_segments_left=sum(r["operational_segment_bytes"] for r in rows))
    (output / "DISK_STEADY.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}))


if __name__ == "__main__":
    main()
