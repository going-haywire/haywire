"""How far a run bails when a node raises: the graph's ``on_exception_bail`` setting, at work (ADR 0066).

A real graph runs in the session's haystack: Begin Play, a sink, and a data node feeding it that
raises on an odd value. The test plays the event source, one Begin Play per frame, under
``studio_user``, whose event loop runs the stop as the studio's does. What each policy ends inside
a frame is tested on the VM (``tests/core/test_execution/test_exception_bail.py``).
"""

from __future__ import annotations

import threading
from typing import Any

import pytest

from haywire.core.execution.event_source import SystemEventType
from haywire.core.signals import GraphDataMutated
from tests.haystack.real_haystack import BEGIN_PLAY, deferred_work_done
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_RAISES_ON_ODD = "haybale-testing:node:BenchLoopRaiseNode"
_SINK = "haybale-testing:node:BenchSinkNode"


@pytest.fixture
def frames(monkeypatch) -> list[float]:
    """The value each frame that got as far as the sink brought it, in order."""
    from haybale_testing.nodes.benchmark.bench_sink_node import BenchSinkNode

    seen: list[float] = []
    monkeypatch.setattr(BenchSinkNode, "worker", lambda self, context, x: seen.append(x))
    return seen


@pytest.fixture
def running(studio_user, haystack, frames) -> Any:
    """The graph, started on an even value, in a haystack left saved; stopped after the test."""
    entry = haystack.create_new()
    begin = entry.editor.create_wrapper(BEGIN_PLAY, position=(0.0, 0.0))
    raiser = entry.editor.create_wrapper(_RAISES_ON_ODD, position=(0.0, 300.0))
    sink = entry.editor.create_wrapper(_SINK, position=(300.0, 0.0))
    assert entry.editor.create_edge(begin.node_id, "exec", sink.node_id, "exec_in")
    assert entry.editor.create_edge(raiser.node_id, "y", sink.node_id, "x")
    entry.graph.force_validation()
    assert haystack.start_execution(entry).ok
    haystack.save_haystack("h")
    yield entry
    haystack.stop_execution(entry)


def _raiser(entry: Any) -> Any:
    (raiser,) = [w for w in entry.graph.node_wrappers.values() if w.registry_key == _RAISES_ON_ODD]
    return raiser


def _run_frame(entry: Any, value: float) -> None:
    """Run one frame on ``value``: an odd one makes the data node raise."""
    _raiser(entry).node.ports["x"].set_value(value)
    assert entry.interpreter.dispatch_system_event(SystemEventType.BEGIN_PLAY) == 1


async def test_by_default_a_run_goes_on_after_a_node_raised(running, frames):
    """The default is ``branch``, which ends no more than the branch that raised."""
    run = running.interpreter
    assert await eventually(lambda: frames == [0.0]), "the run's own Begin Play"

    _run_frame(running, 1.0)
    assert await eventually(lambda: _raiser(running).state.error_runtime is not None), "the node raised"
    _run_frame(running, 2.0)

    assert await eventually(lambda: frames == [0.0, 2.0]), "the next frame ran"
    await deferred_work_done()
    assert running.interpreter is run
    assert running.is_executing is True


async def test_a_run_set_to_bail_the_run_stops_when_a_node_raises(running, frames, haystack):
    """The setting is read at each exception, so changing it while the graph runs applies at once (D4)."""
    assert await eventually(lambda: frames == [0.0])
    running.run_settings.on_exception_bail = "run"

    _run_frame(running, 1.0)

    assert await eventually(lambda: running.is_executing is False)
    assert haystack.is_haystack_dirty is True, "the haystack's file says the graph runs"


async def test_every_window_hears_of_a_bailed_run_once_it_has_stopped(running, frames, studio):
    """The runner that bailed only asks for the stop: stopping waits for the runner, so the loop does it."""
    heard: list[tuple[bool, bool]] = []
    main = threading.current_thread()
    studio.new_session().subscribe(
        GraphDataMutated,
        lambda _signal: heard.append((running.is_executing, threading.current_thread() is main)),
    )
    assert await eventually(lambda: frames == [0.0])
    running.run_settings.on_exception_bail = "run"

    _run_frame(running, 1.0)

    assert await eventually(lambda: heard)
    assert heard == [(False, True)]
