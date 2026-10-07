"""AST-based dependency/side-effect checks, without substring false positives."""

import ast
from pathlib import Path
import unittest

PRODUCTION = Path(__file__).resolve().parents[1]
FORBIDDEN_IMPORTS = frozenset(('oms', 'quote_engine', 'paper_execution', 'accounting', 'market_data',
    'integration', 'research', 'ccxt', 'websockets', 'websocket', 'requests', 'socket', 'asyncio',
    'random', 'time', 'datetime', 'logging', 'subprocess', 'importlib', 'pickle', 'shelve',
    'os', 'pathlib', 'io'))


def violations(source):
    tree = ast.parse(source)
    errors = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            errors.extend(name.name for name in node.names if name.name.split('.')[0] in FORBIDDEN_IMPORTS)
        elif isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split('.')[0] in FORBIDDEN_IMPORTS or node.module == 'os' and any(n.name in ('environ', 'getenv') for n in node.names):
                errors.append(node.module)
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id == 'os' and node.attr in ('environ', 'getenv'):
                errors.append('os.' + node.attr)
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in ('open', 'print', 'exec', 'eval', '__import__'):
                errors.append(node.func.id)
            if isinstance(node.func, ast.Attribute) and node.func.attr in ('read_text', 'read_bytes', 'write_text', 'write_bytes', 'open', 'now', 'utcnow'):
                errors.append(node.func.attr)
    return errors


class PurityTests(unittest.TestCase):
    def test_production_imports_and_calls_are_pure(self):
        paths = (PRODUCTION / '__init__.py', *((PRODUCTION / 'risk_files').glob('*.py')))
        for path in paths:
            with self.subTest(path=path.name):
                self.assertEqual(violations(path.read_text(encoding='utf-8')), [])

    def test_checker_detects_prohibited_dependencies_and_environment_reads(self):
        for name in FORBIDDEN_IMPORTS:
            self.assertTrue(violations(f'import {name}'))
            self.assertTrue(violations(f'from {name}.module import value'))
        for source in ('import os\nx = os.environ', 'from os import environ', 'open("x")',
                       'print("x")', 'file.write_text("x")', 'datetime.now()'):
            self.assertTrue(violations(source))

    def test_checker_does_not_reject_harmless_names_or_substrings(self):
        self.assertEqual(violations('from dataclasses import dataclass\nfrom typing import Optional\n'
            'oldest_pending_new_age_ms = 0\nstream_failure = "socket"\n'), [])

    def test_no_module_level_mutable_runtime_state(self):
        for path in (PRODUCTION / 'risk_files').glob('*.py'):
            for node in ast.parse(path.read_text(encoding='utf-8')).body:
                if isinstance(node, (ast.Assign, ast.AnnAssign)):
                    value = node.value
                    self.assertNotIsInstance(value, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp))
                    if isinstance(value, ast.Call) and isinstance(value.func, ast.Name):
                        self.assertNotIn(value.func.id, ('list', 'dict', 'set'))
