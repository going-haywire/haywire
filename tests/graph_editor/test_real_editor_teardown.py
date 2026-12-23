"""A test's studio leaves nothing behind on the worker once it ends (``real_editor.studio_session``).

The session library system outlives every test of the worker. A graph whose nodes still listen to
its node factory, or a card still subscribed to its skin factory, answers every later reload: a
macro registration rebuilt the macro placements of every earlier test (#601). Nothing outside the
test's studio holds a node of its graph or a card, so once the studio has ended both can be collected.
"""

from __future__ import annotations

import gc
import weakref
from typing import Any

import pytest

from haybale_graph_editor.editors.graph_canvas.ui_node import UINode
from tests.graph_editor.real_editor import discard_pages, open_graph_editor, studio_session
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _cards(node: str) -> list[UINode]:
    gc.collect()
    return [o for o in gc.get_objects() if isinstance(o, UINode) and o.wrapper.node_id == node]


async def test_an_ended_studio_leaves_its_nodes_and_cards_collectable(studio_user, library_system, tmp_path):
    ending = studio_session(library_system, tmp_path)
    studio = next(ending)
    opened = await open_graph_editor(studio_user, studio, nodes=[_ADD])
    node = opened.nodes[0]
    wrapper: Any = weakref.ref(opened.entry.graph.get_node_wrapper(node))
    assert await eventually(lambda: len(_cards(node)) == 1), "the editor has drawn the card"
    del opened, studio

    discard_pages()
    next(ending, None)

    # A validation the release scheduled holds the graph, and its nodes, until its debounce fires.
    assert await eventually(lambda: gc.collect() >= 0 and wrapper() is None)
    assert _cards(node) == []
