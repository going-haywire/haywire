"""RosterChanged / AgentConnected / AgentDisconnected — vocabulary contract."""

from __future__ import annotations

import pytest

from haywire.core.signals import (
    AgentConnected,
    AgentDisconnected,
    RosterChanged,
    Signal,
    SignalDispatcher,
    SignalPeer,
)


@pytest.mark.parametrize("cls", [RosterChanged, AgentConnected, AgentDisconnected])
def test_all_three_are_cross_session(cls):
    """Emitter and subscriber live in different process roles."""
    assert cls.cross_session is True


@pytest.mark.parametrize("cls", [RosterChanged, AgentConnected, AgentDisconnected])
def test_all_three_are_signals(cls):
    assert issubclass(cls, Signal)


def test_roster_changed_is_payload_free():
    """Subscribers re-read RosterCache."""
    RosterChanged()  # must not require arguments


@pytest.mark.parametrize("cls", [AgentConnected, AgentDisconnected])
def test_agent_signals_name_their_principal(cls):
    """Not re-derivable: MCP sessions are not enumerable after the fact."""
    assert cls(principal="scout").principal == "scout"


def test_roster_changed_reaches_a_non_session_peer():
    """The subscriber (the Farmhand host) is not a browser session."""
    dispatcher = SignalDispatcher()
    emitter, host = SignalPeer(dispatcher), SignalPeer(dispatcher)

    seen: list[Signal] = []
    host.subscribe(RosterChanged, seen.append)

    emitter.publish(RosterChanged())

    assert len(seen) == 1


def test_agent_connected_reaches_browser_peers():
    """The subscriber (the shell's presence row) is in a browser session."""
    dispatcher = SignalDispatcher()
    host, shell = SignalPeer(dispatcher), SignalPeer(dispatcher)

    seen: list[AgentConnected] = []
    shell.subscribe(AgentConnected, seen.append)

    host.publish(AgentConnected(principal="scout"))

    assert [s.principal for s in seen] == ["scout"]
