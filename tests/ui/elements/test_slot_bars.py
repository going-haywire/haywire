"""``hui.slot_header`` and ``hui.editor_toolbar``: one look for every slot bar and editor toolbar.

Drawn on a page under NiceGUI's user simulation; the test reads the row's classes, style and
children. The expected values come from the design guide, §8.1a: a slot bar is 36px, an editor
toolbar 32px, both ``var(--hw-bg-surface)`` with a ``--hw-border`` line beneath; without a
``title`` a slot header holds only the icon and dirty dot asked for. The marker classes
``hw-slot-header`` and ``hw-editor-toolbar`` are what the active-slot light is keyed on
(``tests/ui/slots/test_active_slot_css.py``). The same section's rule, never a bare Tailwind
border, is the source scan at the end.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.ui import elements as hui
from tests.ui.panel.on_form import draw_form

pytestmark = [pytest.mark.unit, pytest.mark.anyio]

_REPO = Path(__file__).resolve().parents[3]


async def _row(user: User, bar) -> ui.row:
    """Draw ``bar`` (a ``with`` block) on a page; return its row."""
    rows: list[ui.row] = []

    def draw() -> None:
        with bar() as row:
            rows.append(row)

    await draw_form(user, draw)
    (row,) = rows
    return row


@pytest.mark.parametrize(
    ("bar", "marker", "height"),
    [
        (lambda: hui.slot_header("Single", icon="folder"), "hw-slot-header", "36px"),
        (hui.editor_toolbar, "hw-editor-toolbar", "32px"),
    ],
    ids=["slot header", "editor toolbar"],
)
async def test_a_bar_has_its_height_the_surface_and_a_line_beneath(user: User, bar, marker, height) -> None:
    row = await _row(user, bar)

    assert marker in row.classes
    assert row.style["min-height"] == height
    assert row.style["background"] == "var(--hw-bg-surface)"
    assert row.style["border-bottom"] == "1px solid var(--hw-border)"


async def test_a_slot_header_without_a_title_holds_only_the_icon_and_dirty_dot_asked_for(user: User) -> None:
    clean = list(await _row(user, lambda: hui.slot_header(icon="folder")))
    dirty = list(await _row(user, lambda: hui.slot_header(icon="folder", is_dirty=True)))

    assert [type(c) for c in clean] == [ui.icon]
    assert clean[0].props["name"] == "folder"
    # The dirty dot is one more child, neither an icon nor a label.
    assert len(dirty) == 2
    assert isinstance(dirty[0], ui.icon)
    assert not isinstance(dirty[1], ui.icon | ui.label)


# A Tailwind border class with no colour: preflight leaves it currentColor, a near-white line.
# Spans lines, so a .classes( call split over several is read whole.
_BARE_BORDER = re.compile(r"""\.classes\([^)]*["' ]border(-[btlrxy])?(-[1-9]\d*)?(?=["' ])""")


def _ui_sources() -> list[Path]:
    """Every source file of the haybale libraries and packages; visiongraph is a symlinked other repo."""
    return [
        path
        for path in (*_REPO.glob("barn/*/*/**/*.py"), *_REPO.glob("packages/*/src/**/*.py"))
        if "haybale-visiongraph" not in path.parts
    ]


def test_no_ui_code_draws_a_bare_tailwind_border() -> None:
    sources = _ui_sources()
    assert len(sources) > 100, "the scan found no sources"
    hits = []
    for path in sources:
        text = path.read_text(encoding="utf-8")
        for match in _BARE_BORDER.finditer(text):
            hits.append(f"{path.relative_to(_REPO)}:{text.count(chr(10), 0, match.start()) + 1}")

    assert not hits, f"bare Tailwind border (draws in the text colour): {hits}"
