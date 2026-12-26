"""The studio's real ``AppShell`` on a NiceGUI ``user`` page, for tests through the workspace (CS-V3).

What ``HaywireApp.create_ui`` draws for a window, minus the app around it: the shell of a real
session (``tests/graph_editor/real_editor.py``'s ``studio_session``) over the editor registry of
the session library system, with every slot of the session's workspace and the editors in it.
A reveal, a close or a command the session publishes is answered by the shell and the editors
it holds; a test reads what each slot shows from the page.

    async def test_x(studio_user, studio, open_shell):
        await open_shell()
        studio.session.publish(RevealComponentSource(registry_key=key))
        assert shown_in(studio_user, SlotName.CONTEXT) == binding(ComponentSourceEditor)
"""

from __future__ import annotations

from typing import Any

from nicegui import ui
from nicegui.testing import User

_SLOT_TAB = "slot-tab:"  # the test id a slot gives each tab of its bar (``Slot._stamp_bar_item``)


async def open_studio(
    user: User, studio: Any, shells: list[Any] | None = None, *, session: Any = None, path: str = "/"
) -> Any:
    """Draw the studio's shell for ``studio.session`` on a page and open it; return the shell it drew.

    Every shell the page draws is appended to ``shells``: this one, and the one of each reload of
    the page later (a roster change of the principal's tier, the install modal's reload), which
    draws a new shell, here over the same session. The caller cleans each one up, as
    ``HaywireApp.on_client_deleted`` does for a closed window.

    A second window is another ``User`` on the same simulation (``User(user.http_client)``) that
    opens another ``path``, with the shell drawn for ``session``, such as ``studio.new_session()``.

    A test takes the ``open_shell`` fixture (``conftest.py``) instead, which cleans every shell up
    after the test.
    """
    from haywire.ui.app.shell import AppShell
    from haywire.ui.editor.registry import EditorRegistry

    registry = studio.library_service.injector.get(EditorRegistry)
    drawn = [] if shells is None else shells
    start = len(drawn)

    window_session = studio.session if session is None else session

    @ui.page(path)
    def _page() -> None:
        shell = AppShell(window_session, registry)
        drawn.append(shell)
        shell.render()

    await user.open(path)
    (shell,) = drawn[start:]
    return shell


def binding(editor_cls: Any, document: str | None = None) -> str:
    """The id a slot knows an editor's tab by: its registry key, then ``::`` and its document's id if any.

    The composite identity ``EditorWrapper.editor_binding_id`` documents.
    """
    key = str(editor_cls.class_identity.registry_key)
    return f"{key}::{document}" if document else key


def _slot(user: User, slot: Any) -> Any:
    """The element a slot of the shell is drawn in (``data-hw-slot``)."""
    assert user.client is not None
    (element,) = [el for el in user.client.elements.values() if el.props.get("data-hw-slot") == slot.value]
    return element


def tabs_in(user: User, slot: Any) -> list[str]:
    """The :func:`binding` of each tab in ``slot``'s bar, in order."""
    return [
        str(el.props["data-testid"])[len(_SLOT_TAB) :]
        for el in _slot(user, slot).descendants()
        if str(el.props.get("data-testid", "")).startswith(_SLOT_TAB)
    ]


def _visible(element: Any) -> bool:
    while element is not None:
        if not element.visible:
            return False
        element = element.parent_slot.parent if element.parent_slot is not None else None
    return True


def shown_panel(user: User, slot: Any) -> Any:
    """The tab panel ``slot`` shows, or ``None`` when it shows none or is folded away."""
    for panels in _slot(user, slot).descendants():
        if not isinstance(panels, ui.tab_panels):
            continue
        for panel in panels.descendants():
            if (
                isinstance(panel, ui.tab_panel)
                and panel.props.get("name") == panels.value
                and _visible(panel)
            ):
                return panel
    return None


def shown_in(user: User, slot: Any) -> str | None:
    """The :func:`binding` of the editor ``slot`` shows, or ``None`` when it shows none or is folded away."""
    panel = shown_panel(user, slot)
    return None if panel is None else str(panel.props["data-hw-binding"])
