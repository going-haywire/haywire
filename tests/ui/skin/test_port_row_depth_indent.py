"""Depth indents a port row's CONTENT column, never its pin column.

The load-bearing property: a pin is placed by a negative offset computed from
`card_padding`, which assumes its row begins at the card edge. Indenting the
whole row falsifies that and insets the pin from the border once per nesting
level, silently. Indentation therefore belongs on the content column, whose
geometry no pin offset reads.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING, cast

import pytest

if TYPE_CHECKING:
    from haybale_graph_editor.settings.node_skin_settings import NodeSkinSettings

pytestmark = pytest.mark.unit


@pytest.fixture
def skin():
    """A skin with stubbed geometry settings.

    Built with ``__new__`` — the pattern in ``test_node_skin_is_collapsed.py`` —
    because ``__init__`` needs a widget factory and constructs a real
    ``NodeSkinSettings``. The geometry accessors are ``@property`` reads off
    ``_ui_settings``, so stubbing that bag is what makes them answer.
    """
    from haybale_graph_editor.skins.stacked_skin import StackedNodeSkin

    instance = StackedNodeSkin.__new__(StackedNodeSkin)
    instance._ui_settings = cast(
        "NodeSkinSettings",
        SimpleNamespace(
            card_padding=16,
            pin_gutter=20,
            pin_protrusion=0,
            # The real default is negative — it overlaps into the empty half of the
            # gutter — so the stub uses it rather than a tidier positive number.
            content_gap=-15,
            pin_row_height=24,
            pin_column_width=24,
            card_padding_block=8,
            fold_indent=12,
        ),
    )
    return instance


def test_content_inset_follows_the_live_settings(skin) -> None:
    """Both values are user-editable, so the inset must re-read them, not cache."""
    skin._ui_settings.content_gap = 9
    skin._ui_settings.fold_indent = 20
    assert skin._content_inset(1) == 29


def test_config_indent_follows_the_live_settings(skin) -> None:
    """Both PIN_GUTTER and CONTENT_GAP are user-editable; neither may be cached."""
    skin._ui_settings.pin_gutter = 30
    skin._ui_settings.content_gap = 6
    assert skin._config_indent(0) == 36
