"""Real child-process termination during the clean halt of a multi-epoch session (protocol section 4, cuts 7-8).

The child runs a flat session (two opening cycles, a Q0->Q1 barrier, drain; optionally a final barrier after
the flat end) and is killed with os._exit at one point of the halt: inside the halt replay, right before the
clean certificate is written, after half of it is written and synced, or right after it is complete (before
the journal and lease are released). The parent reopens the original files and asks a successor to accept
the predecessor. Before or during the certificate write, succession must be refused; once the certificate is
complete, it must be accepted and the sealed session must verify offline. Process crash, not power loss.

Usage: python -B -s -m research.ER05_MULTI_EPOCH_CLOCK.halt_crash_probe --output DIR
"""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys

from recovery.recovery_files import fresh_session
from recovery.recovery_files.durable_journal import JournalRecord
from research.run_mexc_supervised_paper import risk_config

CUTS = ("in_halt_replay", "before_certificate", "partial_certificate", "after_certificate")


def child(directory, cut, final_barrier):
    from recovery.recovery_tests.test_multi_epoch_session import HaltAndSuccessionTests
    from recovery.recovery_tests.test_supervised_session import private_session
    case = HaltAndSuccessionTests()
    case.setUp()
    case.base = directory
    owner = case.flattened(renew_after_flat=final_barrier, name="session")
    session = private_session(owner)
    from recovery.recovery_files import state_codec as codec
    fees = session.fixed["fee_schedule"]
    reference = dict(domain=str(Path(session.path).parent.parent), genesis=asdict(session.genesis),
                     risk_config=json.loads(session.genesis.payload_json)["configuration"]["risk_config"],
                     final_accounting=codec.accounting_payload(session.accounting),
                     fee_schedule=dict(maker_rate=str(fees.maker_rate), taker_rate=str(fees.taker_rate)))
    with (directory / "reference.json").open("wb") as stream:
        stream.write(json.dumps(reference).encode())
        stream.flush()
        os.fsync(stream.fileno())
    replay, save = fresh_session.replay_journal, fresh_session._save_new

    def replay_then_crash(*args, **kwargs):
        replay(*args, **kwargs)
        os._exit(86)

    def save_with_crash(path, payload):
        if path.name != "clean_halt.json":
            return save(path, payload)
        if cut == "before_certificate":
            os._exit(86)
        if cut == "partial_certificate":
            data = fresh_session._canonical_payload(payload)
            with path.open("x", encoding="utf-8", newline="\n") as output:
                output.write(data[:len(data) // 2])
                output.flush()
                os.fsync(output.fileno())
            os._exit(86)
        save(path, payload)
        os._exit(86)  # after_certificate: complete and synced, journal and lease never released
    if cut == "in_halt_replay":
        fresh_session.replay_journal = replay_then_crash
    fresh_session._save_new = save_with_crash
    owner.halt()
    raise AssertionError("crash injection was not reached")


def run(output):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    results = []
    for final_barrier in (False, True):
        for cut in CUTS:
            directory = output / f"{cut}{'_final_barrier' if final_barrier else ''}"
            directory.mkdir()
            command = [sys.executable, "-B", "-s", "-m", __package__ + ".halt_crash_probe", "--child", str(directory),
                       "--cut", cut] + (["--final-barrier"] if final_barrier else [])
            process = subprocess.run(command, capture_output=True, text=True, timeout=120)
            (directory / "child.log").write_text(process.stdout + process.stderr, encoding="utf-8")
            if process.returncode != 86:
                raise AssertionError((cut, final_barrier, process.returncode, process.stderr[-2000:]))
            reference = json.loads((directory / "reference.json").read_text())
            domain, genesis = Path(reference["domain"]), JournalRecord(**reference["genesis"])
            config = risk_config(reference["risk_config"])
            session_directory = domain / ("session-" + genesis.session_id)
            certificate = session_directory / "clean_halt.json"
            try:  # the successor's own predecessor check, with the flat predecessor's final accounting
                verdict, error = _successor(domain, config, reference), None
            except Exception as exception:  # any refusal type is recorded; acceptance is the only success
                verdict, error = "REFUSED", f"{type(exception).__name__}: {exception}"
            offline = None
            if certificate.exists() and verdict == "ACCEPTED":
                fresh_session.verify_halted_session_offline(session_directory, config)
                offline = "VERIFIED"
            expected = "ACCEPTED" if cut == "after_certificate" else "REFUSED"
            item = dict(cut=cut, final_barrier=final_barrier, exit=86, certificate_exists=certificate.exists(),
                        successor=verdict, refusal=error, offline=offline, expected=expected, ok=verdict == expected)
            results.append(item)
            (output / "results.json").write_text(json.dumps(results, indent=1), encoding="utf-8")
            print(json.dumps(item), flush=True)
            if not item["ok"]:
                raise AssertionError(item)
    return results


def _successor(domain, config, reference):
    """The predecessor check a new owned session performs (fresh_session._verify_previous), unchanged."""
    from decimal import Decimal
    from accounting.accounting_files.accounting_models import FeeSchedule
    from recovery.recovery_files import state_codec as codec
    fees = FeeSchedule(**{name: Decimal(value) for name, value in reference["fee_schedule"].items()})
    fresh_session._verify_previous(domain, config, codec.accounting(reference["final_accounting"]), fees)
    return "ACCEPTED"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output")
    parser.add_argument("--child")
    parser.add_argument("--cut", choices=CUTS)
    parser.add_argument("--final-barrier", action="store_true")
    args = parser.parse_args()
    if args.child:
        child(Path(args.child), args.cut, args.final_barrier)
    else:
        run(args.output)


if __name__ == "__main__":
    main()
