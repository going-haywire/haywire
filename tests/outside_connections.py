"""Fail a test whose code opens a connection to a machine other than this one (#594).

A suite that reaches the internet is slow (each fetch waits on the network, or on its timeout
when there is none) and depends on what a server answers that day. :class:`OutsideConnections`
refuses every stream connection to an address outside the local machine and fails the test
during which it was tried, naming the test and the address. A test that needs a server serves
one itself on loopback, as ``tests/models/conftest.py``'s ``FakeServer`` does.

It guards this process only: a subprocess a test starts connects unguarded.
"""

from __future__ import annotations

import errno
import ipaddress
import socket
import threading
from collections.abc import Callable, Generator
from typing import Any

import pytest

_Connect = Callable[[socket.socket, Any], Any]


class OutsideConnectionError(ConnectionRefusedError):
    """A connection the test session refused, because its address is not of the local machine."""


def is_local(sock: socket.socket, address: Any) -> bool:
    """Whether a connection of *sock* to *address* stays on this machine, or opens none.

    A Unix socket stays local. A datagram socket's ``connect`` sends nothing; it only picks a
    route, as ``haywire_studio.network.names.primary_address`` does. A stream socket's address
    is local when it is ``localhost``, a loopback address, or the unspecified address, which
    the system connects to this machine. Any other host name counts as outside: the guard does
    not look it up.
    """
    if sock.family not in (socket.AF_INET, socket.AF_INET6) or sock.type != socket.SOCK_STREAM:
        return True
    host = address[0]
    if isinstance(host, bytes | bytearray):
        host = host.decode("ascii", "replace")
    if host.lower() == "localhost":
        return True
    try:
        ip = ipaddress.ip_address(host.partition("%")[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        ip = ip.ipv4_mapped
    return ip.is_loopback or ip.is_unspecified


class OutsideConnections:
    """A plugin that refuses connections to other machines and fails the test that tried one.

    From ``pytest_configure`` to ``pytest_unconfigure`` it replaces ``socket.socket.connect``
    and ``connect_ex``: a connection :func:`is_local` accepts goes through, any other raises
    :class:`OutsideConnectionError` (``connect_ex`` returns ``ECONNREFUSED``), as a host that
    refuses would. Each refusal is recorded, from any thread, and the test phase (setup, call,
    teardown) that ends with one recorded fails, since the code under test may catch the error
    and carry on. A refusal before the first test (an import at collection) fails the first.

    Example::

        config.pluginmanager.register(OutsideConnections(), "outside-connections")
    """

    def __init__(self) -> None:
        self._refused: list[str] = []
        self._lock = threading.Lock()
        self._originals: tuple[_Connect, _Connect] | None = None

    def pytest_configure(self, config: pytest.Config) -> None:
        """Put the guarded ``connect`` and ``connect_ex`` in place."""
        connect, connect_ex = socket.socket.connect, socket.socket.connect_ex
        self._originals = (connect, connect_ex)
        record = self._record

        def guarded_connect(sock: socket.socket, address: Any) -> Any:
            if not is_local(sock, address):
                record(address)
                raise OutsideConnectionError(errno.ECONNREFUSED, f"refused {_name(address)}")
            return connect(sock, address)

        def guarded_connect_ex(sock: socket.socket, address: Any) -> Any:
            if not is_local(sock, address):
                record(address)
                return errno.ECONNREFUSED
            return connect_ex(sock, address)

        # Replacing a method of the standard library's class is the guard itself.
        socket.socket.connect = guarded_connect  # type: ignore[method-assign,assignment]
        socket.socket.connect_ex = guarded_connect_ex  # type: ignore[method-assign,assignment]

    def pytest_unconfigure(self, config: pytest.Config) -> None:
        """Put the original ``connect`` and ``connect_ex`` back."""
        if self._originals is not None:
            # The originals, typed as the guard's _Connect.
            socket.socket.connect, socket.socket.connect_ex = self._originals  # type: ignore[method-assign,assignment]
            self._originals = None

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_setup(self, item: pytest.Item) -> Generator[None, None, None]:
        """Fail the setup of *item* when a refused connection was recorded by its end."""
        try:
            return (yield)
        finally:
            self._fail_on_refused(item, "setup")

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_call(self, item: pytest.Item) -> Generator[None, None, None]:
        """Fail *item* when its body tried a refused connection."""
        try:
            return (yield)
        finally:
            self._fail_on_refused(item, "call")

    @pytest.hookimpl(wrapper=True)
    def pytest_runtest_teardown(self, item: pytest.Item) -> Generator[None, None, None]:
        """Fail the teardown of *item* when a refused connection was recorded by its end."""
        try:
            return (yield)
        finally:
            self._fail_on_refused(item, "teardown")

    def _record(self, address: Any) -> None:
        with self._lock:
            self._refused.append(_name(address))

    def _fail_on_refused(self, item: pytest.Item, phase: str) -> None:
        with self._lock:
            refused, self._refused = self._refused, []
        if refused:
            pytest.fail(
                f"{item.nodeid} ({phase}) opened a connection to {', '.join(refused)}, "
                "which is not this machine: serve what the test needs on loopback "
                "(tests/README.md, *Home and network*)",
                pytrace=False,
            )


def _name(address: Any) -> str:
    """``host:port`` of an IPv4 or IPv6 socket address."""
    host, port = address[0], address[1]
    if isinstance(host, bytes | bytearray):
        host = host.decode("ascii", "replace")
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"
