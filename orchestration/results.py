"""Independent classification of one launch: technical verdict, reconciliation and economic status.

The child's own exit code and summary are observations, never a certificate. The verdict comes
from the domain (native clean-halt certificate re-verified offline by full replay), the bounded
streaming evidence verifier run here again on the launch's files, and the Accounting
reconciliation. PROVISIONAL segment markers are never FINAL. Economic status is a measurement
label, never "profitable".
"""
from contextlib import closing
from pathlib import Path
import sqlite3

from orchestration.contracts import strict_loads
from orchestration.portfolio import inspect
from recovery.recovery_files.durable_journal import fetch_record, read_only_journal_uri
from recovery.recovery_files.streaming_evidence import verify_epoch_trial_evidence_streaming

TECHNICAL = ("VERIFIED_CLEAN", "VERIFIED_CLEAN_WITH_INVENTORY", "VERIFIED_NOT_CLEAN", "INSUFFICIENT_EVIDENCE", "REPLAY_MISMATCH", "RUNNER_UNRESOLVED",
             "NO_SESSION_CREATED")


def _evidence(evidence_dir, journal_path, risk_config):
    evidence_dir = Path(evidence_dir)
    summary_path = evidence_dir / "summary.json"
    if not summary_path.is_file():
        return dict(status="UNQUALIFIED", problems=["RUNNER_SUMMARY_MISSING"])
    summary = strict_loads(summary_path.read_bytes())
    segmented = any(evidence_dir.glob("evidence-*.ndjson"))
    evidence = sorted(evidence_dir.glob("evidence-*.ndjson")) if segmented else [evidence_dir / "trial_evidence.ndjson"]
    frames = sorted(evidence_dir.glob("frames-*.ndjson")) if segmented else [evidence_dir / "frames.ndjson"]
    with closing(sqlite3.connect(read_only_journal_uri(journal_path), uri=True)) as connection:
        genesis = fetch_record(connection, 1)
    try:
        verified = verify_epoch_trial_evidence_streaming(evidence, journal_path, verified_config=risk_config,
            verified_genesis=genesis, expected_final_sha256=summary.get("evidence_final_sha256"), frames_paths=frames)
    except Exception as error:  # a verifier failure is evidence of nothing
        return dict(status="UNQUALIFIED", problems=[f"VERIFIER_FAILED: {type(error).__name__}: {error}"])
    return dict(status=verified["status"], problems=list(verified.get("problems", []))[:20],
                cycles=verified.get("cycles"))


def classify(*, mode, launch, recovery_root, risk_config, evidence_dir, sessions_before):
    portfolio = inspect(recovery_root, risk_config)
    new = [row for row in portfolio["sessions"] if row["session_id"] not in sessions_before]
    report = dict(mode=mode, launch_key=launch["launch_key"], runner_status=launch["status"],
                  exit_code=launch["exit_code"], native_session_id=None, halt=None, evidence=None,
                  reconciliation=None, technical_verdict=None, economic_status="NOT_MEASURED",
                  domain_status=portfolio["status"], residual_inventory=portfolio["residual_inventory"],
                  problems=list(portfolio["problems"]))
    if launch["status"] != "CHILD_EXITED" or len(new) > 1:
        report["technical_verdict"] = "RUNNER_UNRESOLVED"
        return report, portfolio
    if not new:
        # No GENESIS: refused before any native session (an orphan directory would be in problems).
        report["technical_verdict"] = "RUNNER_UNRESOLVED" if portfolio["problems"] else "NO_SESSION_CREATED"
        return report, portfolio
    session = new[0]
    report.update(native_session_id=session["session_id"], halt=session["state"],
                  reconciliation=session.get("reconciliation"))
    journal = Path(session["directory"]) / "journal.sqlite3"
    report["evidence"] = _evidence(evidence_dir, journal, risk_config)
    if session["state"] == "UNVERIFIABLE":
        report["technical_verdict"] = "REPLAY_MISMATCH"
    elif session["state"] not in ("CLEAN", "CLEAN_WITH_INVENTORY"):
        report["technical_verdict"] = "VERIFIED_NOT_CLEAN"
    elif report["evidence"]["status"] != "QUALIFIED_EVIDENCE" or (report["reconciliation"] or {}).get("status") != "RECONCILED":
        report["technical_verdict"] = "INSUFFICIENT_EVIDENCE"
    else:  # CLEAN_WITH_INVENTORY: technically concluded, economically still exposed (never "clean")
        report["technical_verdict"] = "VERIFIED_CLEAN" if session["state"] == "CLEAN" else "VERIFIED_CLEAN_WITH_INVENTORY"
    rec = report["reconciliation"] or {}
    moved = any(rec.get(k) not in (None, "0") for k in ("quote_change", "realized_pnl_change", "fees_change", "residual_base"))
    report["economic_status"] = ("CONDITIONAL_PAPER_MEASUREMENT" if moved and mode in ("PAPER", "PAPER_FIXTURE")
                                 else "NOT_MEASURED")
    report["successor_eligible"] = report["technical_verdict"] == "VERIFIED_CLEAN" and portfolio["status"] == "READY"
    return report, portfolio
