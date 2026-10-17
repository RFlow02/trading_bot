"""D-LR-10 S2: the bounded streaming evidence verifier equals the one-shot verifier.

Every case compares the complete result dicts (verdict, problems in order, counts, Clock
state) of epoch_trial.verify_epoch_trial_evidence and its streaming form, on original
sessions, on the same files split into segments, and on altered evidence and captures.
"""
from contextlib import closing
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from recovery.recovery_benchmarks.benchmark_trial_timing import _venue_market
from recovery.recovery_files import execution_evidence
from recovery.recovery_files.durable_journal import DurableJournal, read_only_journal_uri
from recovery.recovery_files.epoch_trial import read_epoch_evidence, verify_epoch_trial_evidence
from recovery.recovery_files.streaming_evidence import verify_epoch_trial_evidence_streaming
from recovery.recovery_files.trial_evidence import _line
from research.ER05_MULTI_EPOCH_CLOCK.offline_fixture import run
from research.ER05_FWD01_LIVE_PAPER_VALIDATION.offline import offline_only
from research.run_mexc_supervised_paper import risk_config


class Session:
    def __init__(self, directory, scenario, limit):
        self.out = directory / scenario
        with offline_only():
            run(self.out, json.loads(_venue_market()), duration=1800, scenario=scenario, limit=limit)
        self.journal = next((self.out / 'recovery').glob('session-*/journal.sqlite3'))
        with closing(sqlite3.connect(read_only_journal_uri(self.journal), uri=True)) as connection:
            self.genesis = DurableJournal._read_checked(connection)[0]
        self.config = risk_config(json.loads(self.genesis.payload_json)['configuration']['risk_config'])
        self.tail = json.loads((self.out / 'summary.json').read_text())['evidence_final_sha256']
        self.evidence, self.frames = self.out / 'trial_evidence.ndjson', self.out / 'frames.ndjson'
        self.rows = read_epoch_evidence(self.evidence)

    def both(self, evidence=None, frames=None, tail=None, segments=None):
        evidence, frames, tail = evidence or self.evidence, frames or self.frames, self.tail if tail is None else tail
        arguments = dict(verified_config=self.config, verified_genesis=self.genesis, expected_final_sha256=tail)
        one_shot = verify_epoch_trial_evidence(evidence, self.journal, frames_path=frames, **arguments)
        evidence_paths, frames_paths = segments or ([evidence], [frames])
        streaming = verify_epoch_trial_evidence_streaming(evidence_paths, self.journal, frames_paths=frames_paths,
                                                          **arguments)
        return one_shot, streaming


def rechained(path, rows):
    previous = '0' * 64
    with path.open('xb') as stream:
        for number, row in enumerate(rows):
            row.update(sequence=number, previous_sha256=previous)
            raw = _line(row).encode()
            stream.write(raw + b'\n')
            previous = hashlib.sha256(raw).hexdigest()
    return previous


def split(path, directory, parts):
    lines = path.read_bytes().splitlines(keepends=True)
    size, paths = -(-len(lines) // parts), []
    for n in range(parts):
        target = directory / f'{path.stem}-{n}{path.suffix}'
        target.write_bytes(b''.join(lines[n * size:(n + 1) * size]))
        paths.append(target)
    return paths


class StreamingEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix='stark-streaming-evidence-')
        cls.addClassCleanup(cls.temporary.cleanup)
        cls.directory = Path(cls.temporary.name)
        cls.flat = Session(cls.directory, 'flat', 360)    # one renewal, interleaved
        cls.fills = Session(cls.directory, 'fills', 240)  # unmodeled opportunities, HALT_NOT_CLEAN
        cls.fault = Session(cls.directory, 'route_fault', None)  # unresolved tail

    def path(self, name):
        return self.directory / f'{self.id().rsplit(".", 1)[-1]}-{name}'

    def assertSame(self, results, status=None):
        one_shot, streaming = results
        self.assertEqual(streaming, one_shot)
        if status is not None:
            self.assertEqual(one_shot['status'], status)
        return one_shot

    def test_original_sessions_are_identical(self):
        self.assertEqual(self.assertSame(self.flat.both(), 'QUALIFIED_EVIDENCE')['clock']['transitions'], 1)
        self.assertSame(self.fills.both(), 'QUALIFIED_EVIDENCE')
        refused = self.assertSame(self.fault.both(), 'UNQUALIFIED')
        self.assertIn('unresolved journal tail', refused['problems'][0])

    def test_segments_concatenate_to_the_same_result(self):
        for parts in (1, 2, 7):
            directory = self.path(f'parts{parts}')
            directory.mkdir()
            segments = (split(self.flat.evidence, directory, parts), split(self.flat.frames, directory, parts))
            self.assertSame(self.flat.both(segments=segments), 'QUALIFIED_EVIDENCE')

    def test_altered_rows_are_refused_identically(self):
        def first(rows, kind, after=0):
            return next(r for r in rows[after:] if r['kind'] == kind)
        def cycle_with_bindings(rows):
            return next(r for r in rows if r['kind'] == 'CYCLE' and r['payload'].get('event_clock_bindings'))
        alterations = {
            'admitted_count': lambda rows: first(rows, 'CYCLE', 5)['payload'].update(
                admitted_events=first(rows, 'CYCLE', 5)['payload']['admitted_events'] + 1),
            'authority_sequence': lambda rows: first(rows, 'CYCLE', 7)['payload']['clock_authority'].update(
                journal_sequence=first(rows, 'CYCLE', 7)['payload']['clock_authority']['journal_sequence'] + 1),
            'inputs_digest': lambda rows: first(rows, 'CYCLE', 9)['payload']['execution_diagnostics'].update(
                inputs_sha256='0' * 64),
            'unmodeled_total': lambda rows: first(rows, 'CYCLE', 11)['payload']['execution_diagnostics']['unmodeled'].update(
                total=99),
            'decision_clock': lambda rows: first(rows, 'CYCLE', 13)['payload']['decision'].update(
                monotonic_before_ns=first(rows, 'CYCLE', 13)['payload']['decision']['monotonic_before_ns'] - 1),
            'intents': lambda rows: first(rows, 'CYCLE', 15)['payload']['intents'].append(['PLACE', 'invented']),
            'dropped_cycle': lambda rows: rows.remove(first(rows, 'CYCLE', 20)),
            'binding_removed': lambda rows: cycle_with_bindings(rows)['payload']['event_clock_bindings'].pop(),
            'binding_duplicated': lambda rows: cycle_with_bindings(rows)['payload']['event_clock_bindings'].append(
                cycle_with_bindings(rows)['payload']['event_clock_bindings'][0]),
            'renewal_digest': lambda rows: first(rows, 'RENEWAL')['payload'].update(transition_sha256='0' * 64),
            'end_removed': lambda rows: rows.pop(),
            'header_schema': lambda rows: rows[0]['payload'].update(execution_diagnostics='STARK_EXECUTION_DIAGNOSTICS_V2'),
            'order_view': lambda rows: next(r for r in rows if r['kind'] == 'CYCLE'
                and r['payload']['execution_diagnostics'].get('orders'))['payload']['execution_diagnostics']['orders'][0].update(
                    status='FILLED'),
            'cycle_id_missing': lambda rows: first(rows, 'CYCLE', 30)['payload'].pop('cycle_id'),
        }
        for name, alter in alterations.items():
            with self.subTest(name):
                rows = copy.deepcopy(self.flat.rows)
                alter(rows)
                path = self.path(name)
                tail = rechained(path, rows)
                self.assertSame(self.flat.both(evidence=path, tail=tail), 'UNQUALIFIED')

    def test_tail_and_truncation_are_refused_identically(self):
        self.assertSame(self.flat.both(tail='1' * 64), 'UNQUALIFIED')
        truncated = self.path('truncated')
        truncated.write_bytes(self.flat.evidence.read_bytes()[:-1])
        self.assertSame(self.flat.both(evidence=truncated), 'UNQUALIFIED')

    def test_altered_captures_are_refused_identically(self):
        lines = self.flat.frames.read_bytes().splitlines(keepends=True)

        def frame(n, change):
            value = json.loads(lines[n])
            change(value)
            return (json.dumps(value, separators=(',', ':')) + '\n').encode()
        trades = next(n for n, line in enumerate(lines) if json.loads(line)['accepted_trade_indices'])
        alterations = {
            'disposition': lines[:3] + [frame(3, lambda f: f.update(disposition='GAP'))] + lines[4:],
            'admission': lines[:trades] + [frame(trades, lambda f: f.update(accepted_trade_indices=[]))] + lines[trades + 1:],
            'duplicated_frame': lines[:6] + [lines[5]] + lines[6:],
            'truncated': lines[:-1] + [lines[-1][:-1]],
            'lone_carriage_return': lines[:2] + [lines[2].replace(b'{', b'{\r', 1)] + lines[3:],
            'dropped_frame': lines[:8] + lines[9:],
        }
        for name, content in alterations.items():
            with self.subTest(name):
                path = self.path(name)
                path.write_bytes(b''.join(content))
                self.assertSame(self.flat.both(frames=path), 'UNQUALIFIED')

    def test_crlf_capture_is_accepted_identically(self):
        path = self.path('crlf')
        path.write_bytes(b''.join(line[:-1] + b'\r\n' for line in self.flat.frames.read_bytes().splitlines(keepends=True)))
        self.assertSame(self.flat.both(frames=path), 'QUALIFIED_EVIDENCE')

    def test_capacity_belongs_to_the_one_shot_verifier_only(self):
        frames = len(self.flat.frames.read_bytes().splitlines())
        with patch.object(execution_evidence, 'CAPTURE_MAX_FRAMES', frames - 1):
            one_shot, streaming = self.flat.both()
        self.assertEqual(one_shot['status'], 'UNQUALIFIED')
        self.assertIn('capacity', one_shot['problems'][0])
        self.assertEqual(streaming['status'], 'QUALIFIED_EVIDENCE')
        self.assertEqual(streaming, self.flat.both()[0])

    def test_work_file_is_removed(self):
        work = self.path('work')
        work.mkdir()
        _, streaming = self.flat.both()
        verify_epoch_trial_evidence_streaming([self.flat.evidence], self.flat.journal, frames_paths=[self.flat.frames],
            verified_config=self.flat.config, verified_genesis=self.flat.genesis,
            expected_final_sha256=self.flat.tail, work_directory=work)
        self.assertEqual(list(work.iterdir()), [])


if __name__ == '__main__':
    unittest.main()
