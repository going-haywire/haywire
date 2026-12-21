"""A running graph whose structure changes stops, and starts again under autorestart.

A real graph runs in the session's real haystack (``conftest.py``): Begin Play wired to a
control probe. An edit through the graph's editor changes its structure, and the haystack
stops the run once the edit's validation pass is over (ADR 0064: stopping waits for the
runner threads, whose frames may need the validation lock the pass holds). The tests run
under ``studio_user``, whose event loop runs that deferred stop as the studio's does, and wait
on the run's state rather than on time.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.signals import GraphDataMutated
from tests.haystack.real_haystack import ADD, deferred_work_done, make_runnable
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _running(haystack: Any, *, autorestart: bool) -> Any:
    """A runnable graph started through ``haystack`` with ``autorestart`` set; the set left saved."""
    entry = haystack.create_new()
    make_runnable(entry)
    entry.run_settings.autorestart = autorestart
    assert haystack.start_execution(entry).ok
    haystack.save_haystack("h")
    return entry


def _edit_structure(entry: Any) -> None:
    """Add a node, and run the edit's validation pass now rather than after its debounce."""
    entry.editor.create_wrapper(ADD, position=(600.0, 0.0))
    entry.graph.force_validation()


async def _settled(entry: Any, interpreter: Any) -> None:
    """Wait until the run ``interpreter`` belonged to is over: stopped, or replaced by a restart."""
    assert await eventually(lambda: entry.interpreter is not interpreter), "the run was stopped"


async def test_a_structural_edit_stops_a_running_graph(studio_user, haystack):
    entry = _running(haystack, autorestart=False)
    first = entry.interpreter

    _edit_structure(entry)
    await _settled(entry, first)

    assert entry.is_executing is False


async def test_under_autorestart_the_graph_runs_again_on_the_new_structure(studio_user, haystack):
    entry = _running(haystack, autorestart=True)
    first = entry.interpreter

    _edit_structure(entry)
    await _settled(entry, first)

    try:
        assert entry.is_executing is True
        assert len(entry.interpreter.current_graph.node_wrappers) == 3
    finally:
        haystack.stop_execution(entry)


async def test_under_autorestart_a_graph_that_no_longer_compiles_stays_stopped(
    studio_user, haystack, monkeypatch, caplog
):
    from haybale_testing.nodes.testbed.control_payload_probe import ControlPayloadProbeNode

    entry = _running(haystack, autorestart=True)
    first = entry.interpreter
    # The probe stands for a node whose device went away while the graph ran.
    monkeypatch.setattr(ControlPayloadProbeNode, "on_assembly", lambda self: (False, "missing its device"))

    _edit_structure(entry)
    await _settled(entry, first)

    assert entry.is_executing is False
    assert entry.interpreter is None


async def test_the_stop_waits_for_the_edits_validation_pass_to_end(studio_user, haystack):
    """Stopping inside the pass would wait on runner threads that may need the pass's lock (ADR 0064)."""
    entry = _running(haystack, autorestart=False)
    first = entry.interpreter
    during_the_pass: list[bool] = []
    entry.graph.subscribe_to_validation(lambda result: during_the_pass.append(entry.is_executing))

    _edit_structure(entry)

    assert during_the_pass == [True]
    await _settled(entry, first)
    assert entry.is_executing is False


@pytest.mark.parametrize(
    ("autorestart", "compiles", "runs_after"),
    [(False, True, False), (True, True, True), (True, False, False)],
    ids=["stopped", "restarted", "restart-failed"],
)
async def test_every_session_hears_the_run_change_and_the_haystack_is_dirty(
    studio_user, studio, haystack, monkeypatch, autorestart, compiles, runs_after
):
    """The deferred stop is announced, and dirties the set, as a stop after a worker's bail does (#241).

    The edit's own pass announces the edit while the graph still runs; the last announcement
    must come after the stop, so the haystack's play button shows the run as it now is.
    """
    from haybale_testing.nodes.testbed.control_payload_probe import ControlPayloadProbeNode

    entry = _running(haystack, autorestart=autorestart)
    first = entry.interpreter
    if not compiles:
        monkeypatch.setattr(
            ControlPayloadProbeNode, "on_assembly", lambda self: (False, "missing its device")
        )
    running_when_heard: list[bool] = []
    peer = studio.new_session()
    peer.subscribe(GraphDataMutated, lambda _signal: running_when_heard.append(entry.is_executing))

    _edit_structure(entry)
    await _settled(entry, first)

    try:
        assert running_when_heard[0] is True
        assert running_when_heard[-1] is runs_after
        assert entry.is_executing is runs_after
        assert haystack.is_haystack_dirty is True
    finally:
        haystack.stop_execution(entry)


async def test_a_value_edit_inside_a_running_group_leaves_the_run_alone(
    studio_user, studio, haystack, tmp_path
):
    """A value edit is not a structure change: the host is marked unsaved and keeps running.

    The structural edit after it shows that a restart would have been seen: of the two edits,
    only that one causes one.
    """
    from haybale_testing.nodes.testbed.add_float_probe import AddFloatProbeNode
    from haywire.barn.builtin.nodes.graph_node import SUBGRAPH_KEY, GraphNode
    from haywire.barn.builtin.nodes.subgraph_io import SubgraphInputNode, SubgraphOutputNode
    from haywire.core.graph.subgraph import SubgraphDefinition
    from tests.conftest import make_node

    entry = haystack.create_new()
    graph = entry.graph
    definition = graph.add_subgraph(SubgraphDefinition(key="sg", label="Group"))
    make_node(definition, SubgraphInputNode.class_identity.registry_key)
    make_node(definition, SubgraphOutputNode.class_identity.registry_key)
    interior = make_node(definition, AddFloatProbeNode.class_identity.registry_key)
    card = make_node(graph, GraphNode.class_identity.registry_key, node_data={"store": {SUBGRAPH_KEY: "sg"}})
    assert isinstance(card.node, GraphNode)
    card.node.reconcile_interface()
    make_runnable(entry)
    graph.force_validation()
    assert haystack.save_graph(entry, save_as=tmp_path / "graphs" / "host.haywire")
    entry.run_settings.autorestart = True
    assert haystack.start_execution(entry).ok
    runs = [entry.interpreter]

    def note_a_new_run(_signal: object) -> None:
        if entry.interpreter is not runs[-1]:
            runs.append(entry.interpreter)

    studio.session.subscribe(GraphDataMutated, note_a_new_run)  # each restart is announced

    try:
        interior.mark_value_edited()
        assert await eventually(lambda: entry.unsaved), "the host hears the edit"
        graph.force_validation()
        await deferred_work_done()
        assert len(runs) == 1
        assert entry.is_executing is True

        _edit_structure(entry)
        await deferred_work_done()

        assert len(runs) == 2
        assert entry.is_executing is True
    finally:
        haystack.stop_execution(entry)
