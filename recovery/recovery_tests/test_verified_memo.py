"""D1.4B-3 Gate B: content-keyed verification reuse keeps every integrity verdict.

Equivalence with the original formulas, exact keys, bounded memory, and detection
of retroactive changes to rows whose earlier verdicts are already memoized.
"""
from contextlib import closing
import json
import math
from pathlib import Path
import random
import sqlite3
import tempfile
import unittest

from recovery.recovery_files import state_codec as codec
from recovery.recovery_files.durable_journal import (
    JournalIntegrityError, JournalValidationError, VerifiedMemo, _canonical_payload, _is_canonical_text,
    _validate_json, exact_key,
)
from recovery.recovery_files.history_inspection import inspect_recovery_history
from recovery.recovery_files.recovery_coordinator import RecoveryCoordinator
from recovery.recovery_files.recovery_gate import RecoveryState
from recovery.recovery_files.state_bridge import RecoveryStateError
from recovery.recovery_tests.test_supervised_session import cycle, initialize, private_session


def original_validate(value):
    # Verbatim pre-D1.4B-3 rule set, as the reference for equivalence.
    if type(value) is dict:
        for key, item in value.items():
            if type(key) is not str:
                raise JournalValidationError("payload keys must be strings")
            key.encode("utf-8")
            original_validate(item)
    elif type(value) is list:
        for item in value:
            original_validate(item)
    elif type(value) is str:
        value.encode("utf-8")
    elif value is not None and type(value) not in (bool, int, float):
        raise JournalValidationError("payload must contain only JSON values")


def verdict(function, *arguments):
    try:
        return ("ok", function(*arguments))
    except (JournalValidationError, ValueError, TypeError, UnicodeError) as error:
        return ("error", type(error).__name__ if not isinstance(error, JournalValidationError) else "JournalValidationError")


class VerifiedMemoTests(unittest.TestCase):
    def test_canonical_text_verdict_equals_original_formula(self):
        texts = ['{}', '{"a":1}', '{"b":1,"a":2}', '{"a":1.0}', '{"a":true}', '{"a":[1,{"b":null}]}',
                 '[1]', '1', '"x"', '{"a":NaN}', '{"a":Infinity}', '{"a":"\\ud800"}', '{"\\udc00":1}',
                 '{"a":"\\ud83d\\ude00"}', '{"a":"\\\\ud800"}', '{"a":"\\u00e9"}', '{"a": 1}', '{"a":1e5}',
                 '{"a":-0.0}', '{"a":"x\\u0000"}', 'not json', '{"a":1}{', '{"a":12345678901234567890123}']
        def original(text):
            return _canonical_payload(json.loads(text)) == text
        for text in texts:
            with self.subTest(text=text):
                self.assertEqual(verdict(_is_canonical_text, text), verdict(original, text))

    def test_validate_json_verdict_equals_original_rules(self):
        generator = random.Random(1431)
        leaves = [None, True, False, 0, -7, 2 ** 70, 1.5, -0.0, math.inf, 'x', '\ud800', '\U0001f600', (1,),
                  b'b', 3j, frozenset(), object()]
        def build(depth):
            roll = generator.random()
            if depth > 3 or roll < .4:
                return generator.choice(leaves)
            if roll < .7:
                return [build(depth + 1) for _ in range(generator.randrange(4))]
            keys = ['k', 'é', '\udc01', 1, None, ('t',)]
            return {generator.choice(keys): build(depth + 1) for _ in range(generator.randrange(4))}
        for index in range(3000):
            value = build(0)
            with self.subTest(index=index):
                self.assertEqual(verdict(_validate_json, value), verdict(original_validate, value))

    def test_keys_distinguish_types_and_memo_is_bounded_and_never_stores_failures(self):
        self.assertEqual(1, 1.0)
        self.assertNotEqual(exact_key((1,)), exact_key((1.0,)))
        self.assertNotEqual(exact_key((1,)), exact_key((True,)))
        memo, calls = VerifiedMemo(10), []
        def compute(value):
            calls.append(value)
            return value
        self.assertEqual(memo.get('a', lambda: compute(1), 6), 1)
        self.assertEqual(memo.get('a', lambda: compute(2), 6), 1)
        memo.get('b', lambda: compute(3), 6)  # evicts 'a' to stay within 10 bytes
        self.assertEqual(memo.get('a', lambda: compute(4), 6), 4)
        self.assertEqual(memo.get('huge', lambda: compute(5), 11), 5)
        self.assertEqual(memo.get('huge', lambda: compute(6), 11), 6)  # over budget: never stored
        def failing():
            calls.append('failed')
            raise ValueError('not stored')
        for _ in range(2):
            with self.assertRaises(ValueError):
                memo.get('bad', failing, 1)
        self.assertEqual(calls, [1, 3, 4, 5, 6, 'failed', 'failed'])


class RetroactiveChangeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='stark-d14b3-memo-')
        self.addCleanup(temporary.cleanup)
        self.owner = RecoveryCoordinator()
        self.addCleanup(lambda: private_session(self.owner) is not None and private_session(self.owner)._close())
        initialize(self.owner, Path(temporary.name) / 'domain')
        cycle(self.owner)
        cycle(self.owner, 1070, 1140)
        cycle(self.owner, 1140, 1210)
        self.session = private_session(self.owner)
        # Warm every memo with the original verified rows.
        inspect_recovery_history(self.session.path, self.session.risk.risk_config, verified_genesis=self.session.genesis)

    def rewrite(self, sequence, change):
        with closing(sqlite3.connect(self.session.path)) as connection:
            text = connection.execute('SELECT payload_json FROM journal_records WHERE sequence=?', (sequence,)).fetchone()[0]
            connection.execute('UPDATE journal_records SET payload_json=? WHERE sequence=?', (change(text), sequence))
            connection.commit()

    def inspect(self):
        return inspect_recovery_history(self.session.path, self.session.risk.risk_config, verified_genesis=self.session.genesis)

    def test_noncanonical_rewrite_of_validated_row_is_rejected(self):
        self.rewrite(3, lambda text: text.replace(':', ': ', 1))
        with self.assertRaises(JournalIntegrityError):
            self.session.journal.read_records()

    def test_digest_consistent_rewrite_of_checkpoint_is_caught_by_the_next_prefix(self):
        def forge(text):
            payload = json.loads(text)
            payload['state']['audit']['entries'][0]['recorded_at_ms'] += 1
            payload['state_sha256'] = codec.digest(payload['state'])  # internally consistent forgery
            return _canonical_payload(payload)
        self.rewrite(5, forge)
        with self.assertRaisesRegex(RecoveryStateError, 'checkpoint digest'):
            self.inspect()
        with self.assertRaises(Exception):
            cycle(self.owner, 1210, 1280)
        self.assertIs(self.owner.state, RecoveryState.HALTED)

    def test_changed_risk_decision_in_a_memoized_prepared_row_is_decoded_again(self):
        def change(text):
            payload = json.loads(text)
            payload['risk']['decision']['next_latch']['last_evaluated_at_ms'] += 1
            return _canonical_payload(payload)
        self.rewrite(3, change)
        with self.assertRaisesRegex(RecoveryStateError, 'RiskLatch progression|checkpoint digest'):
            self.inspect()


if __name__ == '__main__':
    unittest.main()
