"""The file of the File Viewer tab in front is the session's active file.

Each File Viewer tab holds one file: "Open in File Viewer" in the Files browser reveals one per
file. Bringing a tab to the front makes its file the active one (``SessionContext.active_file``),
which the Files browser and other followers hear as a signal; bringing back a tab whose file is
active already tells them nothing new.

The studio's real shell (``real_shell.py``) holds the tabs in its edit slot; a tab is brought to
the front as the browser reports a click on it.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.editors.graph_editor import GraphEditor
from haybale_studio.editors.file_viewer import FileViewerEditor
from haywire.core.session.context import SessionContext
from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.studio.real_shell import binding, shown_in

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def files(tmp_path: Path) -> tuple[Path, Path]:
    a, b = tmp_path / "a.txt", tmp_path / "b.txt"
    a.write_text("a")
    b.write_text("b")
    return a, b


@pytest.fixture
def heard(studio: Any) -> list[Any]:
    """Each ``SessionContext.active_file`` signal the session publishes, in order."""
    signals: list[Any] = []
    studio.session.subscribe(SessionContext.active_file, signals.append)
    return signals


def _view(user: Any, studio: Any, path: Path) -> None:
    """Open ``path`` in a File Viewer tab, as "Open in File Viewer" reveals it."""
    with user:
        studio.session.publish(Reveal(editor=FileViewerEditor, binding_id=str(path), label=path.name))


def _bring_to_front(user: Any, tab: str) -> None:
    """Click the edit slot's tab ``tab`` (a :func:`binding`): the browser reports the bar's new value."""
    assert user.client is not None
    (bar,) = [
        el
        for el in user.client.elements.values()
        if isinstance(el, ui.tabs)
        and tab in [t.props.get("name") for t in el.descendants() if isinstance(t, ui.tab)]
    ]
    UserInteraction(user, {bar}, None).trigger("update:modelValue", tab)


async def test_a_file_opened_in_the_viewer_becomes_the_active_file(
    studio_user, studio, open_shell, files
) -> None:
    a, _b = files
    await open_shell()

    _view(studio_user, studio, a)

    assert shown_in(studio_user, SlotName.EDIT) == binding(FileViewerEditor, str(a))
    assert studio.session.context.active_file == a


async def test_bringing_a_viewer_tab_to_the_front_makes_its_file_the_active_one(
    studio_user, studio, open_shell, files, heard
) -> None:
    a, b = files
    await open_shell()
    _view(studio_user, studio, a)
    _view(studio_user, studio, b)
    heard.clear()

    _bring_to_front(studio_user, binding(FileViewerEditor, str(a)))

    assert shown_in(studio_user, SlotName.EDIT) == binding(FileViewerEditor, str(a))
    assert studio.session.context.active_file == a
    assert len(heard) == 1


async def test_bringing_back_a_tab_whose_file_is_active_tells_no_one(
    studio_user, studio, open_shell, haystack, files, heard
) -> None:
    """A graph's tab in front leaves the active file as it was; the file's tab comes back to it."""
    a, _b = files
    entry = haystack.create_new()
    await open_shell()
    _view(studio_user, studio, a)
    with studio_user:
        studio.session.publish(Reveal(editor=GraphEditor, binding_id=entry.binding_id))
    assert studio.session.context.active_file == a
    heard.clear()

    _bring_to_front(studio_user, binding(FileViewerEditor, str(a)))

    assert shown_in(studio_user, SlotName.EDIT) == binding(FileViewerEditor, str(a))
    assert heard == []
