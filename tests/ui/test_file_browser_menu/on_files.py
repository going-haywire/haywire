"""The Files editor on a page of a real session, and its right-click menu as a user meets it (CS-V2, CS-V3).

The editor is the studio's ``LazyFileBrowserEditor``, drawn by its ``EditorWrapper`` in a session of
``real_editor.studio_session``: it lists the project folder (the session's workspace root, the
test's ``tmp_path``) and opens its menu through the session's ``SessionFileMenuProvider``, over the
panels the barn's libraries register. The browser is the one thing outside the process: a
right-click is the ``contextmenu`` event the tree's listener emits (the row's key, which is the
file's path, and the pointer's position), a dismissal is the popup's ``popup-close``, and a row's
click is a click.

    files = await open_files(user, studio)
    menu = right_click(user, files, tmp_path / "notes.bin")
    click(user, menu.rows[0])
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nicegui import ui
from nicegui.testing import User

from haywire.ui.components.popup.popup import Popup
from haywire.ui.elements.elements import MENU_ROW_CLASS
from tests.graph_editor.real_editor import Studio
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import send


@dataclass
class Menu:
    """A menu open on the page: its popup and its rows, top to bottom."""

    popup: Popup
    rows: list[ui.element]


def open_menus(user: User) -> list[Popup]:
    """The popups on the page that are open."""
    assert user.client is not None
    return [el for el in user.client.elements.values() if isinstance(el, Popup) and el.is_open]


def menu_of(popup: Popup) -> Menu:
    rows = [el for el in popup.descendants() if MENU_ROW_CLASS in el.classes]
    return Menu(popup=popup, rows=rows)


def the_open_menu(user: User) -> Menu | None:
    """The one menu open on the page, or ``None``."""
    menus = open_menus(user)
    assert len(menus) <= 1, f"{len(menus)} menus open at once"
    return menu_of(menus[0]) if menus else None


async def open_files(user: User, studio: Studio) -> ui.tree:
    """Draw the Files editor of ``studio``'s session on a page; return its tree once the project is read."""
    from haybale_studio.editors.file_browser import LazyFileBrowserEditor
    from haywire.ui.editor.registry import EditorRegistry
    from haywire.ui.editor.wrapper import EditorWrapper

    registry = studio.library_service.injector.get(EditorRegistry)
    wrapper = EditorWrapper(
        LazyFileBrowserEditor.class_identity.registry_key, LazyFileBrowserEditor, registry, studio.session
    )
    studio.windows.append(wrapper)

    @ui.page("/")
    def _page() -> None:
        wrapper.on_focus()  # a slot activates a wrapper before it draws it
        with ui.element("div").classes("w-full h-screen") as panel:
            wrapper.draw(panel)

    await user.open("/")
    assert not wrapper.state.get_errors(), wrapper.state.get_errors()

    def tree() -> Any:
        assert user.client is not None
        return next((el for el in user.client.elements.values() if isinstance(el, ui.tree)), None)

    # The project is read in a worker thread; the tree is drawn once it is.
    assert await eventually(lambda: tree() is not None), "the Files editor drew no tree"
    return tree()


def _keys(nodes: list[dict[str, Any]]) -> set[str]:
    """Every node id of a tree's ``nodes``, its children's at every depth included."""
    below = {key for node in nodes for key in _keys(node.get("children") or [])}
    return {str(node["id"]) for node in nodes} | below


def right_click(user: User, tree: ui.tree, path: Path) -> Menu | None:
    """Right-click ``path``'s row in the tree, as the browser reports it; the menu it opened, or ``None``."""
    assert str(path) in _keys(tree.props["nodes"]), f"{path.name} is not in the tree"
    send(user, tree, "contextmenu", {"key": str(path), "x": 40, "y": 60})
    return the_open_menu(user)


def dismiss(user: User, menu: Menu) -> None:
    """Close the menu as a click beside it does: the popup's component reports it closed."""
    send(user, menu.popup, "popup-close")
