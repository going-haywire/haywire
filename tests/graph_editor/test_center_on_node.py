"""A reveal pans the canvas on screen so the middle of the node's card sits in the middle of the viewport.

A real graph editor (``tests/graph_editor/real_editor.py``) hears ``RevealGraphInstance``, as a search
result or a problem's link publishes it, and a test reads the point the server asks the browser's zoom
container to centre on. The zoom container measures the viewport in the browser, so the point is what
the server decides. That a reveal selects the node and brings the tab forward is
``test_graph_editor_reveal_instance.py``'s.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.core.node.layout import STAGE
from haywire.core.signals import RevealGraphInstance
from tests.graph_editor.real_editor import OpenGraph, open_graph_editor, record_browser
from tests.graph_editor.test_graph_editor_views import _view_on_screen

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _laid_out(view: str, *, on_stage: bool, **layout: float) -> Any:
    """A ``prepare`` giving the one node ``layout`` and a place on the stage or not, opened on ``view``."""

    def prepare(entry: Any) -> None:
        (wrapper,) = entry.graph.node_wrappers.values()
        props = wrapper.node.props
        props.on_stage = on_stage
        for name, value in layout.items():
            setattr(props, name, value)
        entry.graph.props.open_view = view

    return prepare


async def _centred_on(user: Any, opened: OpenGraph) -> list[list[Any]]:
    """Reveal the node; the points the server then asks the browser to centre on."""
    sent = record_browser(user)
    with user:
        opened.session.publish(
            RevealGraphInstance(graph_id=opened.entry.graph.graph_id, node_id=opened.nodes[0])
        )
    return [args for _element, method, args in sent.calls if method == "centerOn"]


async def test_a_reveal_pans_to_the_middle_of_the_card(studio_user, studio):
    layout = {"posX": 100.0, "posY": 40.0, "width": 200.0, "height": 60.0}
    prepare = _laid_out("patch", on_stage=False, **layout)
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT], prepare=prepare)

    assert await _centred_on(studio_user, opened) == [[200.0, 70.0]]


async def test_a_reveal_on_the_stage_pans_to_the_card_on_the_stage(studio_user, studio):
    """The stage draws its cards ``STAGE.origin`` in from the canvas's corner, and by their stage layout."""
    layout = {"posX": 900.0, "stage_x": 10.0, "stage_y": 20.0, "stage_width": 40.0, "stage_height": 20.0}
    prepare = _laid_out("stage", on_stage=True, **layout)
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT], prepare=prepare)
    assert _view_on_screen(studio_user) == "stage"

    assert await _centred_on(studio_user, opened) == [[STAGE.origin + 30.0, STAGE.origin + 30.0]]


async def test_a_reveal_of_a_node_the_stage_does_not_show_leaves_the_viewport(studio_user, studio):
    opened = await open_graph_editor(
        studio_user, studio, nodes=[_PRINT], prepare=_laid_out("stage", on_stage=False)
    )
    assert _view_on_screen(studio_user) == "stage"

    assert await _centred_on(studio_user, opened) == []
