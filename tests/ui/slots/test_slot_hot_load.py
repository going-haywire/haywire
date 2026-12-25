"""A library installed or taken out while the studio's page is open: the slots follow without a reload.

The studio's real shell is drawn for a real session (``on_slot.py``). A library of the test's own
is scanned into the session's editor registry while the page is open, as an install does, and
taken out again, as its disable does; the registry tells the slots. The file's own library holds
two ``required`` EDIT editors (``Ten`` and ``Thirty``, by their ``order``) and a document editor.

The expected values come from:

- ``docs/architecture/studio/app-shell/app-shell-arch.md``: ``required`` editors come from the
  registry; "each slot adds them when it is built, and adds a new one when a library installs
  it, without a reload";
- ``EditorIdentity.order``: "Sort priority within a slot (lower = earlier in the bar)", "ties fall
  back to registration order", and the
  docstring of ``Slot._reorder_required_binding`` (a hot-loaded one keeps the ``required`` block
  ahead of the other tabs, as the page built from the registry has it).

That a library taken out closes its editors' tabs is a characterization, said so there.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    binding,
    drop_editor_library,
    editor_library_in,
    shown_in,
    tabs_in,
)
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT = SlotName.EDIT

_BASE = (
    EDITOR_PRELUDE
    + """
@editor(default_slot=SlotName.EDIT, label="Ten", order=10)
class Ten(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("ten")


@editor(default_slot=SlotName.EDIT, label="Thirty", order=30)
class Thirty(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("thirty")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Doc")
class Doc(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("doc")
"""
)


def _late(order: int, opens: str = "REQUIRED") -> str:
    """A library of one EDIT editor, ``Late``, at ``order``."""
    return (
        EDITOR_PRELUDE
        + f"""
@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.{opens}, label="Late", order={order})
class Late(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("late")
"""
    )


_OWN_DOCS = (
    EDITOR_PRELUDE
    + """
@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_PAYLOAD, label="Sheet")
class Sheet(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("sheet")
"""
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(library_system, tmp_path_factory.mktemp("hot_load"), {"base": _BASE}) as library:
        yield library


def _tab(editors: EditorLibrary, name: str, document: str | None = None) -> str:
    return binding(editors.editor("base", name), document)


def _reveal(user: Any, studio: Any, editor: Any, document: str | None = None) -> None:
    """Publish a ``Reveal`` on the session, as a file browser or a menu entry does."""
    with user:
        studio.session.publish(Reveal(editor=editor, binding_id=document))


@pytest.mark.parametrize(
    ("order", "place"),
    [(5, 0), (20, 1), (40, 2), (30, 2)],
    ids=["before the lowest", "between", "after the highest", "a tie goes after the one registered first"],
)
async def test_a_required_editor_a_library_installs_joins_the_bar_at_its_order(
    studio_user, editor_library, open_shell, editors, order, place
):
    await open_shell()
    assert tabs_in(studio_user, EDIT) == [_tab(editors, "Ten"), _tab(editors, "Thirty")]

    late = binding(editor_library({"late": _late(order)}).editor("late", "Late"))

    expected = [_tab(editors, "Ten"), _tab(editors, "Thirty")]
    expected.insert(place, late)
    assert await eventually(lambda: tabs_in(studio_user, EDIT) == expected)


async def test_a_required_editor_a_library_installs_joins_ahead_of_the_open_documents(
    studio_user, studio, editor_library, open_shell, editors
):
    """Whatever its order: ``Late`` sorts after ``Doc`` (100, the default) and still goes first."""
    await open_shell()
    _reveal(studio_user, studio, editors.editor("base", "Doc"), "a.txt")

    late = binding(editor_library({"late": _late(150)}).editor("late", "Late"))

    expected = [_tab(editors, "Ten"), _tab(editors, "Thirty"), late, _tab(editors, "Doc", "a.txt")]
    assert await eventually(lambda: tabs_in(studio_user, EDIT) == expected)
    assert shown_in(studio_user, EDIT) == _tab(editors, "Doc", "a.txt"), "the tab in front stays in front"


async def test_a_required_editor_a_library_installs_joins_its_own_slot_alone(
    studio_user, editor_library, open_shell, editors
):
    await open_shell()

    late = binding(editor_library({"late": _late(5)}).editor("late", "Late"))

    assert await eventually(lambda: late in tabs_in(studio_user, EDIT))
    for slot in (SlotName.ACTION, SlotName.CONTEXT, SlotName.INFO, SlotName.ASIDE):
        assert late not in tabs_in(studio_user, slot), slot


@pytest.mark.parametrize("opens", ["ON_CONTEXT", "ON_PAYLOAD"])
async def test_an_editor_a_library_installs_that_is_not_required_opens_no_tab(
    studio_user, editor_library, open_shell, editors, opens
):
    await open_shell()
    before = tabs_in(studio_user, EDIT)

    editor_library({"late": _late(5, opens)})

    assert tabs_in(studio_user, EDIT) == before


async def test_the_tabs_of_a_library_taken_out_close(
    studio_user, studio, editor_library, open_shell, editors
):
    """Characterization: the tabs of an editor no library has any more close, documents included."""
    await open_shell()
    library = editor_library({"sheets": _OWN_DOCS})
    sheet = library.editor("sheets", "Sheet")
    _reveal(studio_user, studio, sheet, "x.csv")
    _reveal(studio_user, studio, sheet, "y.csv")
    assert shown_in(studio_user, EDIT) == binding(sheet, "y.csv")

    drop_editor_library(library)

    assert await eventually(
        lambda: tabs_in(studio_user, EDIT) == [_tab(editors, "Ten"), _tab(editors, "Thirty")]
    )
