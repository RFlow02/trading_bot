"""No external network; permit only asyncio's local socket-pair on Windows."""
from contextlib import contextmanager
import ipaddress
import socket
from unittest.mock import patch


@contextmanager
def offline_only():
    connect, connect_ex, resolve = socket.socket.connect, socket.socket.connect_ex, socket.getaddrinfo
    def local(address):
        if not isinstance(address, tuple):
            raise RuntimeError('FWD01_EXTERNAL_NETWORK_FORBIDDEN')
        try:
            allowed = ipaddress.ip_address(address[0]).is_loopback
        except ValueError:
            allowed = address[0] == 'localhost'
        if not allowed:
            raise RuntimeError('FWD01_EXTERNAL_NETWORK_FORBIDDEN')
    def guarded(sock, address):
        local(address)
        return connect(sock, address)
    def guarded_ex(sock, address):
        local(address)
        return connect_ex(sock, address)
    def guarded_resolve(host, port, *args, **kwargs):
        local((host, port))
        return resolve(host, port, *args, **kwargs)
    with patch.object(socket.socket,'connect',guarded), patch.object(socket.socket,'connect_ex',guarded_ex), \
            patch.object(socket,'getaddrinfo',guarded_resolve):
        yield
