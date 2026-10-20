"""Offline audit guard: allow Windows asyncio loopback, deny external sockets."""
from pathlib import Path
import sys
directory=str(Path(__file__).resolve().parent)
sys.path[:]=[p for p in sys.path if str(Path(p).resolve())!=directory]
def guard(event,args):
    if event=='socket.connect':
        address=args[1]
        if isinstance(address,tuple) and address[0] in ('127.0.0.1','::1'):
            return
        raise RuntimeError('DEEP_AUDIT_EXTERNAL_NETWORK_DENIED')
    if event in ('socket.getaddrinfo','socket.sendto'):
        raise RuntimeError('DEEP_AUDIT_EXTERNAL_NETWORK_DENIED')
sys.addaudithook(guard)
