"""D-LR-10 S11: mutation matrix of segmented evidence, seals, archive and retention.

Same engine and rules as the multi-epoch matrix (research.ER05_MULTI_EPOCH_CLOCK.mutations):
each mutation is an exact source replacement in a SEPARATE clean checkout, the named tests
run (their unmutated baseline must pass first) and the checkout is restored. Detected only
if a named test fails on its assertion path; import/syntax failures are INVALID.

Usage: python -B -s -m research.ER05_LONG_RUN_BOUNDED_MEMORY.lr_d_lr_10_mutations --checkout DIR --output DIR
"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from research.ER05_MULTI_EPOCH_CLOCK.mutations import apply, run_tests

S = "recovery.recovery_tests."
SEG, ARC, S2 = S + "test_evidence_segments", S + "test_evidence_archive", S + "test_streaming_evidence"
CURSOR, JOURNAL, FILES = SEG + ".SegmentCursorTests", SEG + ".JournalSealTests", SEG + ".SegmentedEvidenceTests"
ES, SB, FS = "recovery/recovery_files/evidence_segments.py", "recovery/recovery_files/state_bridge.py", "recovery/recovery_files/fresh_session.py"
SE, EA = "recovery/recovery_files/streaming_evidence.py", "recovery/recovery_files/evidence_archive.py"

MUTATIONS = [
    dict(id="D01", invariant="every seal record is verified by the journal replay",
         sites=[(SB, "                segments.on_seal(record, payload, previous_record=records[index - 1])", "                pass")],
         tests=[JOURNAL + ".test_an_altered_seal_record_is_refused_by_the_replay"]),
    dict(id="D02", invariant="a session that does not declare segments refuses every seal",
         sites=[(SB, '            _require(segments is not None, "unknown control record in a session without evidence segments")\n'
                     "            try:\n                segments.on_seal(",
                     "            try:\n                segments is not None and segments.on_seal(")],
         tests=[JOURNAL + ".test_an_undeclared_session_refuses_seals"]),
    dict(id="D03", invariant="a seal immediately follows an execution checkpoint (never a barrier)",
         sites=[(ES, 'previous_record.event_type == "RECOVERY_STATE_CHECKPOINT" and previous_record.sequence == record.sequence - 1',
                     "previous_record.sequence == record.sequence - 1")],
         tests=[CURSOR + ".test_manifest_digest_and_adjacency_are_required"]),
    dict(id="D04", invariant="sealed frame numbers continue the previous segment",
         sites=[(ES, '        self._file(payload["frames"], frames_name, self.frames_next, self.frames_tail, self.policy["max_frames"])',
                     '        self._file(payload["frames"], frames_name, payload["frames"]["first"], self.frames_tail, self.policy["max_frames"])')],
         tests=[CURSOR + ".test_each_rule_refuses"]),
    dict(id="D05", invariant="the manifest digest is bound to the seal payload",
         sites=[(ES, '        _require(payload["manifest_sha256"] == hashlib.sha256(manifest_bytes(payload)).hexdigest(),\n'
                     '                 "seal manifest digest differs from its payload")\n', "")],
         tests=[CURSOR + ".test_manifest_digest_and_adjacency_are_required"]),
    dict(id="D06", invariant="seals form one chain",
         sites=[(ES, '        _require(payload["previous_seal_sha256"] == self.previous, "seal chain differs")', "        pass")],
         tests=[CURSOR + ".test_each_rule_refuses"]),
    dict(id="D07", invariant="a barrier after a seal is refused explicitly before COMMIT",
         sites=[(FS, '        _require(last == self.last_checkpoint, "a transition must immediately follow an execution checkpoint")\n', "")],
         tests=[JOURNAL + ".test_a_seal_never_shares_a_boundary_with_a_barrier"]),
    dict(id="D08", invariant="the streaming verifier binds files and manifests to their seals",
         sites=[(SE, "            problems += _segment_problems(rows, capture, journal, evidence_paths, frames_paths)",
                     "            problems += []")],
         tests=[FILES + ".test_files_are_bound_to_their_seals_and_manifests"]),
    dict(id="D09", invariant="a sealed file must be exactly the sealed bytes (not only the same concatenation)",
         sites=[(SE, "            if {key: observed[key] for key in keys} != {key: seal[kind][key] for key in keys}:",
                     "            if False:")],
         tests=[FILES + ".test_files_are_bound_to_their_seals_and_manifests"]),
    dict(id="D10", invariant="the operational copy is removed only after the archive re-reads to the same bytes",
         sites=[(EA, '        _require(readback == (original, size), f"{target.name} does not re-read to the original bytes")',
                     "        pass")],
         tests=[ARC + ".ArchiveTests.test_archive_faults_never_remove_the_operational_copy"]),
    dict(id="D11", invariant="a selected dataset is never deleted",
         sites=[(EA, '    if (archive.directory / HOLD_DATASET).exists():\n        reasons.append("HOLD_DATASET")',
                     '    if False:\n        reasons.append("HOLD_DATASET")')],
         tests=[ARC + ".ArchiveTests.test_holds_summary_and_archive_integrity_keep_the_detail"]),
    dict(id="D12", invariant="detail is kept for the whole retention window",
         sites=[(EA, '    elif datetime.fromisoformat(index["closed_at"]) + window > now:', "    elif False:")],
         tests=[ARC + ".ArchiveTests.test_retention_deletes_only_after_the_window_and_the_dry_run_equals_the_execution"]),
    dict(id="D13", invariant="every deletion re-checks every rule (a stale plan never deletes)",
         sites=[(EA, '        _require(not record.get("deleted_at") and not _deletable(archive, entry["file"], record, now, window),',
                     '        _require(not record.get("deleted_at"),')],
         tests=[ARC + ".ArchiveTests.test_holds_summary_and_archive_integrity_keep_the_detail"]),
    dict(id="D14", invariant="only a SESSION_VERIFIED_FINAL session can lose its detail",
         sites=[(EA, '    if index["outcome"] != FINAL:\n        reasons.append("NOT_SESSION_VERIFIED_FINAL")',
                     '    if False:\n        reasons.append("NOT_SESSION_VERIFIED_FINAL")')],
         tests=[ARC + ".ArchiveTests.test_a_quarantined_or_unqualified_session_is_held_for_investigation"]),
    dict(id="D15", invariant="an insufficient disk budget closes openings and drains",
         sites=[(ES, "        return projected > budget_bytes", "        return False")],
         tests=[FILES + ".test_a_budget_too_small_for_the_declared_duration_closes_openings_and_drains"]),
    dict(id="D16", invariant="the streaming verifier keeps every one-shot binding check",
         sites=[(SE, '        if intents != [tuple(value[:2]) for value in payload["intents"]]:', "        if False:")],
         tests=[S2 + ".StreamingEvidenceTests.test_altered_rows_are_refused_identically"]),
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkout", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--only", nargs="*")
    args = parser.parse_args()
    checkout, out, python = Path(args.checkout).resolve(), Path(args.output).resolve(), sys.executable
    out.mkdir(parents=True, exist_ok=False)
    head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=checkout, capture_output=True, text=True).stdout.strip()
    if subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True, text=True).stdout.strip():
        raise SystemExit("the mutation checkout must be clean")
    rows = []
    for mutation in [m for m in MUTATIONS if not args.only or m["id"] in args.only]:
        baseline, log = run_tests(checkout, mutation["tests"], python)
        (out / f"{mutation['id']}_baseline.log").write_text(log, encoding="utf-8")
        row = dict(id=mutation["id"], invariant=mutation["invariant"], tests=mutation["tests"], baseline=baseline,
                   sites=[dict(file=f, old_sha256=hashlib.sha256(o.encode()).hexdigest()) for f, o, _ in mutation["sites"]])
        if baseline["exit"] or baseline["failed"]:
            row["verdict"] = "BASELINE_NOT_GREEN"
        else:
            originals = apply(checkout, mutation["sites"])
            try:
                mutated, log = run_tests(checkout, mutation["tests"], python)
            finally:
                for name, text in originals.items():
                    (checkout / name).write_bytes(text.encode("utf-8"))
            (out / f"{mutation['id']}_mutated.log").write_text(log, encoding="utf-8")
            row["mutated"] = mutated
            row["verdict"] = "INVALID_DETECTION" if mutated["invalid"] else "DETECTED" if mutated["failed"] else "SURVIVED"
        rows.append(row)
        print(row["id"], row["verdict"], row.get("mutated", {}).get("failed", [])[:2], flush=True)
    clean = not subprocess.run(["git", "status", "--porcelain"], cwd=checkout, capture_output=True, text=True).stdout.strip()
    counts = {v: sum(r["verdict"] == v for r in rows) for v in ("DETECTED", "SURVIVED", "INVALID_DETECTION", "BASELINE_NOT_GREEN")}
    (out / "MUTATION_MATRIX.json").write_text(json.dumps(dict(schema="STARK_D_LR_10_MUTATION_MATRIX_V1", head=head,
        python=sys.version, rows=rows, checkout_clean_after=clean, counts=counts), indent=1), encoding="utf-8")
    print(json.dumps(counts))
    if counts["DETECTED"] != len(rows) or not clean:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
