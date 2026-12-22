"""A graph saved outside every volume is marked on its row: only this machine can find its file.

A haystack stores a graph in a volume by its volume path, which every machine with that volume
resolves; a graph outside every volume is stored by its absolute path. ``tmp_path`` is the
project folder, the project volume; a folder beside it is in no volume.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.haystack.real_haystack import open_haystack_editor, saved

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _marked(user: Any, panel: Any, entry: Any) -> bool:
    """Whether ``entry``'s row carries the outside-every-volume mark."""
    test_id = f"haystack-entry:{entry.binding_id}"
    (row,) = [el for el in panel.descendants() if el.props.get("data-testid") == test_id]
    marks = user.find(marker="haystack-outside-volumes").elements
    return any(el in marks for el in row.descendants())


async def test_only_a_graph_outside_every_volume_is_marked(
    studio_user, studio, haystack, tmp_path, tmp_path_factory
):
    outside = saved(haystack, tmp_path_factory.mktemp("elsewhere") / "a.haywire")
    inside = saved(haystack, tmp_path / "graphs" / "b.haywire")

    panel = await open_haystack_editor(studio_user, studio)

    assert _marked(studio_user, panel, outside)
    assert not _marked(studio_user, panel, inside)
