"""A Save icon shows only while its document has something to save, as in the haystack editor.

A document that was never saved shows no Save either until it is edited; Save As
stays available. Ctrl+S works whether or not the icon shows. Without edit
access the icon never shows.

Each editor is real, drawn by its ``EditorWrapper`` on a NiceGUI ``user`` page
(``tests/graph_editor/real_editor.py``); a test edits the document as the user
does and reads what the header shows. The access tier is the one input faked.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.ui.elements.path_fit import FittedPath
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import OpenGraph, Studio, open_graph_editor
from tests.ui.user_wait import eventually

pytestmark = pytest.mark.integration

_PROBE = "haybale-testing:node:AddFloatProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the test: ``tier(AccessTier.VIEW)``; the provider is restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


def _in(panel: Any, kind: type) -> list[Any]:
    """The elements of ``kind`` drawn inside ``panel``."""
    return [el for el in panel.descendants() if isinstance(el, kind)]


def _save_button(panel: Any) -> Any:
    """The Save icon in the header drawn inside ``panel``."""
    (button,) = [el for el in _in(panel, ui.button) if el.props.get("icon") == "save"]
    return button


def _click(user: Any, element: Any) -> None:
    UserInteraction(user, {element}, None).click()


def _saved_to(path: Path) -> Any:
    """A ``prepare`` that writes the new graph to ``path``, as for a graph opened from its file."""

    def prepare(entry: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        entry.save(save_as=path)
        assert entry.path == path
        assert not entry.unsaved

    return prepare


async def _clean(
    user: Any, studio: Studio, tmp_path: Path, *, saved: bool, nodes: Sequence[str] = ()
) -> OpenGraph:
    """An editor over a document with nothing to save: written to ``tmp_path``, or never saved.

    The first validation of the ``nodes`` placed before the draw marks the document unsaved, as
    on a graph's first look; it is written after that, so no setup step is left to mark it.
    """
    opened = await open_graph_editor(user, studio, nodes=nodes)
    if nodes:
        assert await eventually(lambda: opened.entry.unsaved), "the nodes' first validation"
    if saved:
        opened.entry.save(save_as=tmp_path / "a.haywire")
        assert await eventually(lambda: not opened.wrapper.state.is_dirty)
    assert not opened.entry.unsaved
    return opened


async def _edited(opened: OpenGraph, edit: str = "node") -> None:
    """Edit the document through its editor, as the user does, and wait for the header.

    ``node`` adds a node, as the node menu does; ``value`` sets a port value of the first
    node, as its widget does, which announces only that the document became unsaved.
    """
    if edit == "node":
        opened.entry.editor.create_wrapper(_PROBE, position=(10, 10))
    else:
        assert opened.entry.editor.set_property(opened.nodes[0], "value_a", 3.0)
    assert await eventually(lambda: opened.entry.unsaved), "validation marks the edit unsaved"
    # The tab's dirty mark is set by the same header refresh that shows or hides Save.
    assert await eventually(lambda: opened.wrapper.state.is_dirty)


# ---------------------------------------------------------------------------
# graph editor
# ---------------------------------------------------------------------------


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("saved", "edit"),
    [(True, "node"), (True, "value"), (False, "node")],
    ids=["saved", "saved-value-edit", "never-saved"],
)
async def test_the_graph_editor_shows_save_once_the_document_is_edited(
    studio_user, studio, tmp_path, saved, edit
):
    nodes = [_PROBE] if edit == "value" else []
    opened = await _clean(studio_user, studio, tmp_path, saved=saved, nodes=nodes)
    save = _save_button(opened.panel)
    assert not save.visible

    await _edited(opened, edit)

    assert save.visible


@pytest.mark.anyio
async def test_saving_hides_the_graph_editors_save(studio_user, studio, tmp_path):
    opened = await _clean(studio_user, studio, tmp_path, saved=True)
    await _edited(opened)
    save = _save_button(opened.panel)

    _click(studio_user, save)

    assert await eventually(lambda: not opened.entry.unsaved)
    assert await eventually(lambda: not save.visible)


@pytest.mark.anyio
async def test_the_graph_editor_hides_save_without_edit_access(studio_user, studio, tmp_path, tier):
    tier(AccessTier.OPERATE)
    opened = await _clean(studio_user, studio, tmp_path, saved=True)

    await _edited(opened)

    assert not _save_button(opened.panel).visible


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("where", "shown"),
    [
        ("graphs/deep/a.haywire", Path("graphs/deep/a.haywire")),
        ("outside", None),  # the full path, filled in below
        (None, None),
    ],
    ids=["in-the-project", "outside-the-project", "never-saved"],
)
async def test_the_graph_header_shows_the_path_from_the_project_root(
    studio_user, studio, tmp_path, tmp_path_factory, where, shown
):
    """Inside the project the path starts at its root; elsewhere it is shown whole; unsaved, no path."""
    path = None
    if where == "outside":
        path = shown = tmp_path_factory.mktemp("elsewhere") / "a.haywire"
    elif where is not None:
        path = tmp_path / where
    opened = await open_graph_editor(studio_user, studio, prepare=_saved_to(path) if path else None)

    (line,) = _in(opened.panel, FittedPath)

    assert line.path == shown


# ---------------------------------------------------------------------------
# code editor and component source
# ---------------------------------------------------------------------------


async def _draw(user: Any, studio: Studio, editor_class: Any, binding_id: str | None = None) -> Any:
    """Draw ``editor_class`` by its ``EditorWrapper`` on a page; return the element it is drawn in."""
    from haywire.ui.editor.registry import EditorRegistry
    from haywire.ui.editor.wrapper import EditorWrapper

    registry = studio.library_service.injector.get(EditorRegistry)
    wrapper = EditorWrapper(
        editor_class.class_identity.registry_key,
        editor_class,
        registry,
        studio.session,
        binding_id=binding_id,
    )
    drawn_in: list[Any] = []

    @ui.page("/")
    def _page() -> None:
        drawn_in.clear()
        wrapper.on_focus()
        with ui.element("div").classes("w-full h-screen") as panel:
            wrapper.draw(panel)
        drawn_in.append(panel)

    await user.open("/")
    assert not wrapper.state.get_errors(), f"the editor failed to draw: {wrapper.state.get_errors()}"
    return drawn_in[0]


def _set_text(user: Any, panel: Any, text: str) -> None:
    """Replace the text in the editor's CodeMirror, as the browser reports a change."""
    (cm,) = _in(panel, ui.codemirror)
    with user.client:
        cm.value = text


@pytest.mark.anyio
async def test_the_code_editor_shows_save_while_the_text_differs(studio_user, studio, tmp_path):
    from haybale_studio.editors.code_editor import CodeEditor

    (tmp_path / "a.py").write_text("old", encoding="utf-8")
    panel = await _draw(studio_user, studio, CodeEditor, str(tmp_path / "a.py"))
    save = _save_button(panel)
    assert not save.visible

    _set_text(studio_user, panel, "new")
    assert save.visible

    _set_text(studio_user, panel, "old")
    assert not save.visible


@pytest.mark.anyio
async def test_saving_hides_the_code_editors_save(studio_user, studio, tmp_path):
    from haybale_studio.editors.code_editor import CodeEditor

    (tmp_path / "a.py").write_text("old", encoding="utf-8")
    panel = await _draw(studio_user, studio, CodeEditor, str(tmp_path / "a.py"))
    _set_text(studio_user, panel, "new")
    save = _save_button(panel)

    _click(studio_user, save)

    assert (tmp_path / "a.py").read_text(encoding="utf-8") == "new"
    assert not save.visible


@pytest.mark.anyio
async def test_component_source_shows_save_while_the_text_differs(studio_user, studio):
    """On a component of an editable library; nothing is saved, so its file is left as it is."""
    from haybale_studio.editors.component_source_editor import ComponentSourceEditor

    studio.session.context.active_component = _PROBE
    panel = await _draw(studio_user, studio, ComponentSourceEditor)
    save = _save_button(panel)
    (cm,) = _in(panel, ui.codemirror)
    original = cm.value
    assert not save.visible

    _set_text(studio_user, panel, original + "\n# edited")
    assert save.visible

    _set_text(studio_user, panel, original)
    assert not save.visible
