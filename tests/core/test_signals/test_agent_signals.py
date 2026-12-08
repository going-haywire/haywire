"""RosterChanged / AgentConnected / AgentDisconnected — vocabulary contract."""

from __future__ import annotations

from haywire.core.signals import (
    AgentConnected,
    RosterChanged,
    Signal,
    SignalDispatcher,
    SignalPeer,
)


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
