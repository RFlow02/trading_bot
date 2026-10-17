"""Task-local offline test harness. Permit asyncio's loopback socketpair only."""
import os
from pathlib import Path
import socket
import sys
import unittest

def network_guard(event, args):
    if event == 'socket.connect':
        address = args[1]
        if not isinstance(address, tuple) or address[0] not in ('127.0.0.1', '::1', 'localhost'):
            raise AssertionError('OFFLINE_TEST_EXTERNAL_CONNECTION_FORBIDDEN: '+repr(address))
    if event == 'socket.getaddrinfo' and args[0] not in ('127.0.0.1', '::1', 'localhost', None):
        raise AssertionError('OFFLINE_TEST_EXTERNAL_DNS_FORBIDDEN: '+repr(args[0]))

sys.addaudithook(network_guard)
root = Path(sys.argv[1]).resolve()
os.chdir(root)
sys.path.insert(0, str(root))
names=sys.argv[2:]
if names:
    suite=unittest.defaultTestLoader.loadTestsFromNames(names)
else:
    import run_tests
    suite=run_tests.load_tests(unittest.defaultTestLoader, None, None)
result=unittest.TextTestRunner(verbosity=2).run(suite)
raise SystemExit(not result.wasSuccessful())
