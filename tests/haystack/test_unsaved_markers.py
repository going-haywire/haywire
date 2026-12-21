"""The save icon on a graph's row in the Haystack editor follows the graph's unsaved changes.

A value edit announces only ``GraphUnsavedChanged``: the graph keeps its structure, so nothing
else tells the list to redraw. The graph editor's own Save is covered in
``tests/graph_editor/test_save_shown_only_when_dirty.py``.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haywire.api.workbench import hui
from tests.haystack.real_haystack import ADD, open_haystack_editor, saved
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _row_saves(panel: Any, entry: Any) -> list[Any]:
    """The save icons on ``entry``'s row: one, or none.

    The header has a save icon of its own, for the haystack.
    """
    test_id = f"haystack-entry:{entry.binding_id}"
    (row,) = [el for el in panel.descendants() if el.props.get("data-testid") == test_id]
    return [
        el for el in row.descendants() if isinstance(el, ui.button) and el.props.get("icon") == hui.icon.save
    ]


@pytest.fixture
async def edited(haystack, tmp_path, studio_user, studio) -> Any:
    """``(entry, panel)``: a saved graph's entry whose port value was edited while its row was shown."""
    entry = saved(haystack, tmp_path / "graphs" / "a.haywire", [ADD])
    panel = await open_haystack_editor(studio_user, studio)
    assert not _row_saves(panel, entry)

    (node_id,) = entry.graph.node_wrappers
    assert entry.editor.set_property(node_id, "value_a", 3.0)
    return entry, panel


async def test_a_value_edit_shows_save_on_the_graphs_row(edited):
    entry, panel = edited

    assert await eventually(lambda: len(_row_saves(panel, entry)) == 1)


async def test_save_on_the_row_saves_that_graph_and_goes(edited, studio_user):
    entry, panel = edited
    assert await eventually(lambda: len(_row_saves(panel, entry)) == 1)
    before = entry.path.read_text(encoding="utf-8")

    (save,) = _row_saves(panel, entry)
    UserInteraction(studio_user, {save}, None).click()

    assert await eventually(lambda: not _row_saves(panel, entry))
    assert entry.path.read_text(encoding="utf-8") != before
