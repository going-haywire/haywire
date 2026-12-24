"""The Files editor's right-click menu: what it offers for a file, and what it holds while it is open.

The expected behaviour is the docstring of ``FileBrowserState`` (the right-clicked file is held
while the menu is open, and cleared on any dismissal), of ``FileMenu`` and of the studio's
file-menu panels (``haybale_studio.panels.file_browser.menu.file``: a text file offers the Code
Editor, any file the File Viewer; a row sets the session's active file and reveals its editor on
the file; each needs ``admin``, as docs/guides/security.md §9 says), ``hui.menu_row``'s (a row's
click closes the menu it was drawn in), and ``LazyFileBrowserEditor._on_node_context``'s (the menu
opens only on a file of the tree the editor drew).

The Files editor lists a project folder of real files under ``tmp_path`` in a real session, and
its menu is built from the panels the barn's libraries register (``on_files.py``). A reveal is the
``Reveal`` the session's bus carries, where the shell picks it up.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from nicegui.testing import User

from haybale_studio.states.file_browser_state import FileBrowserState
from haywire.core.access import AccessTier
from haywire.core.signals import Reveal
from tests.graph_editor.real_editor import Studio
from tests.haystack.real_haystack import graph_file
from tests.ui.test_file_browser_menu.on_files import dismiss, open_files, right_click, the_open_menu
from tests.ui.widget.on_page import click, send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


def _held(studio: Studio) -> Path | None:
    """The file the session's menu state holds."""
    return studio.session.context.data[FileBrowserState].right_clicked_file


def _reveals(studio: Studio) -> list[Any]:
    """The reveals published on the session from now on, in order."""
    heard: list[Any] = []
    studio.session.subscribe(Reveal, heard.append)
    return heard


@pytest.fixture
def notes(tmp_path: Path) -> Path:
    """A file in the project that no editor of the studio edits as text."""
    path = tmp_path / "notes.bin"
    path.write_bytes(b"\x00\x01")
    return path


@pytest.fixture
def script(tmp_path: Path) -> Path:
    """A Python file in the project, which the Code Editor edits."""
    path = tmp_path / "script.py"
    path.write_text("print('hi')\n")
    return path


async def test_a_right_clicked_file_is_held_while_its_menu_is_open(
    user: User, studio: Studio, notes: Path
) -> None:
    tree = await open_files(user, studio)

    menu = right_click(user, tree, notes)

    assert menu is not None
    assert menu.rows
    assert _held(studio) == notes


async def test_dismissing_the_menu_lets_the_file_go(user: User, studio: Studio, notes: Path) -> None:
    tree = await open_files(user, studio)
    menu = right_click(user, tree, notes)
    assert menu is not None

    dismiss(user, menu)

    assert the_open_menu(user) is None
    assert _held(studio) is None


async def test_any_file_offers_the_file_viewer_on_it(user: User, studio: Studio, notes: Path, tier) -> None:
    """The row reveals the File Viewer on the file, makes the file the session's active one, and closes."""
    from haybale_studio.editors.file_viewer import FileViewerEditor

    tier(AccessTier.ADMIN)
    tree = await open_files(user, studio)
    heard = _reveals(studio)
    menu = right_click(user, tree, notes)
    assert menu is not None
    (row,) = menu.rows  # a file no editor edits as text has the File Viewer only

    click(user, row)

    (reveal,) = heard
    assert (reveal.editor, reveal.binding_id, reveal.label) == (FileViewerEditor, str(notes), notes.name)
    assert studio.session.context.active_file == notes
    assert the_open_menu(user) is None
    assert _held(studio) is None


async def test_a_text_file_offers_the_code_editor_first(
    user: User, studio: Studio, script: Path, tier
) -> None:
    from haybale_studio.editors.code_editor import CodeEditor
    from haybale_studio.editors.file_viewer import FileViewerEditor

    tier(AccessTier.ADMIN)
    tree = await open_files(user, studio)
    heard = _reveals(studio)

    rows = []
    for index in range(2):  # a row's click closes the menu, so each is opened again
        menu = right_click(user, tree, script)
        assert menu is not None
        rows.append(len(menu.rows))
        click(user, menu.rows[index])

    assert rows == [2, 2]
    assert [(reveal.editor, reveal.binding_id) for reveal in heard] == [
        (CodeEditor, str(script)),
        (FileViewerEditor, str(script)),
    ]


@pytest.mark.parametrize("name", ["script.py", "demo.haywire"])
async def test_below_admin_a_files_menu_opens_nothing(
    user: User, studio: Studio, tmp_path: Path, name: str, tier
) -> None:
    """Every row of the Files menu needs admin (#657); with none left, no menu opens, and the file goes.

    A text file's rows are the Code Editor's and the File Viewer's; a graph's, the graph section
    (Load into Haystack) and the File Viewer's. At admin the same files offer them
    (``test_a_text_file_offers_the_code_editor_first``, ``test_graph_file_menu``).
    """
    path = tmp_path / name
    if path.suffix == ".haywire":
        graph_file(path)
    else:
        path.write_text("print('hi')\n")
    tier(AccessTier.EDIT)
    tree = await open_files(user, studio)

    assert right_click(user, tree, path) is None
    assert _held(studio) is None


async def test_a_folder_opens_no_menu(user: User, studio: Studio, tmp_path: Path, notes: Path) -> None:
    (tmp_path / "folder").mkdir()
    (tmp_path / "folder" / "inside.bin").write_bytes(b"\x00")
    tree = await open_files(user, studio)

    assert right_click(user, tree, notes) is not None  # a file's right-click opens one
    dismiss(user, the_open_menu(user))  # type: ignore[arg-type]
    assert right_click(user, tree, tmp_path / "folder") is None
    assert _held(studio) is None


@pytest.mark.parametrize("where", ["outside", "undrawn"])
async def test_a_menu_opens_only_on_a_file_of_the_drawn_tree(
    user: User, studio: Studio, tmp_path_factory: pytest.TempPathFactory, notes: Path, where: str
) -> None:
    """A key the tree does not hold opens nothing (#657), even when it names a real file.

    The key comes from the browser. ``outside`` is a file beside the project, ``undrawn`` a file
    in it that the tree leaves out (a dot-file): the menu opens on the tree's own files only.
    """
    if where == "outside":
        stray = tmp_path_factory.mktemp("elsewhere") / "stray.bin"
    else:
        stray = notes.parent / ".stray.bin"
    stray.write_bytes(b"\x00")
    tree = await open_files(user, studio)
    assert right_click(user, tree, notes) is not None  # a file of the tree opens one
    dismiss(user, the_open_menu(user))  # type: ignore[arg-type]

    send(user, tree, "contextmenu", {"key": str(stray), "x": 40, "y": 60})

    assert the_open_menu(user) is None
    assert _held(studio) is None
