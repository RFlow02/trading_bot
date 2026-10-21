"""Audit-only network guard; no credentials, connections or signing."""
import sys
from pathlib import Path

# Retain the audit hook without polluting STARK's attested import search path.
guard_directory = str(Path(__file__).resolve().parent)
sys.path[:] = [entry for entry in sys.path if str(Path(entry).resolve()) != guard_directory]

def guard(event, args):
    if event == 'socket.connect':
        address = args[1]
        if isinstance(address, tuple) and address[0] in ('127.0.0.1', '::1'):
            return
        raise RuntimeError('AUDIT_OFFLINE_NETWORK_DENIED:' + event)
    if event in ('socket.getaddrinfo', 'socket.sendto'):
        raise RuntimeError('AUDIT_OFFLINE_NETWORK_DENIED:' + event)

sys.addaudithook(guard)
