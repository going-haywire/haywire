"""A canvas follows the studio's edge hit padding, and a closed one stops following it.

The hit padding is a studio setting, not a graph prop: ADR 0045 (*Widths*) adds
``EdgeDefaultSettings.hit_padding`` to every edge's hit area, and canvas.vue sets
``--hw-edge-hit-padding`` from the canvas's ``edge-hit-padding`` prop. A real graph editor
(``tests/graph_editor/real_editor.py``) is opened as a tab of a real slot, and the test reads the
props of the canvas element: what the browser is sent. ``tests/ui/harness/test_edge_appearance.py``
checks in the browser what the padding draws.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.di.config import get_settings_registry
from tests.graph_editor.real_editor import canvas_of, open_graph_editor, open_graph_tabs
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_HIT_PADDING = "ui.edge.default.hit_padding"


def _padding(canvas: Any) -> Any:
    """The hit padding the canvas element carries."""
    return canvas.props.get("edge-hit-padding")


@pytest.fixture
def set_padding() -> Iterator[Any]:
    """Set the studio's hit padding, as the settings panel writes it; reset after the test."""
    registry = get_settings_registry()
    yield lambda value: registry.set_global(_HIT_PADDING, value)
    registry.reset_global(_HIT_PADDING)


async def test_a_canvas_starts_with_the_studios_hit_padding(studio_user, studio, set_padding):
    """A canvas drawn after the setting changed carries the value set, not the declared default."""
    set_padding(7)

    await open_graph_editor(studio_user, studio)

    assert _padding(canvas_of(studio_user)) == 7


async def test_a_change_of_the_studios_hit_padding_reaches_an_open_canvas(studio_user, studio, set_padding):
    await open_graph_editor(studio_user, studio)
    canvas = canvas_of(studio_user)

    set_padding(3)

    assert _padding(canvas) == 3


async def test_a_closed_tabs_canvas_no_longer_follows_the_hit_padding(studio_user, studio, set_padding):
    tabs = await open_graph_tabs(studio_user, studio, [[]])
    (opened,) = tabs.graphs
    canvas = canvas_of(studio_user)
    before = _padding(canvas)
    tabs.close(studio_user, opened)
    assert await eventually(lambda: not tabs.is_open(studio_user, opened))

    set_padding(5)

    assert _padding(canvas) == before
