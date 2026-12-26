"""The studio's shell as a page shows it, besides its slots: its bars, the key listener, the gate.

The shell is the studio's own ``AppShell`` for a real session (``tests/studio/real_shell.py``),
drawn over the session library system's editor registry. ``draw_shell`` draws it as
``real_shell.open_studio`` does, and records every shell its page draws: a page the shell itself
reloads (a roster change of the principal's tier) draws a second one, which the ``shell_page``
fixture (``conftest.py``) cleans up with the first.

A test acts as the browser does, through ``tests/ui/widget/on_page.py``: the key listener's
reports (``send_key``, ``aim``), a click on a top-bar button (``click``). It reads back what the
page shows, through NiceGUI's public ``props``, ``text`` and ``style``: the keymap the listener
was given (``client_keymap``), the level mode the gate was given (``gate_mode``), the status bar's
texts (``status_texts``), the top bar's Save (``save_button``), the notices shown (``notices``).
"""

from __future__ import annotations

from typing import Any

from nicegui import ui
from nicegui.testing import User

from haywire.ui import elements as hui
from tests.ui.widget.on_page import send

__all__ = [
    "aim",
    "client_keymap",
    "draw_shell",
    "gate_mode",
    "keymap_listener",
    "notices",
    "save_button",
    "send_key",
    "status_texts",
]


async def draw_shell(user: User, studio: Any, shells: list[Any]) -> Any:
    """Draw the studio's shell for ``studio.session`` on a page and open it; return the shell.

    Every shell the page draws, a reload's too, is appended to ``shells``.
    """
    from haywire.ui.app.shell import AppShell
    from haywire.ui.editor.registry import EditorRegistry

    registry = studio.library_service.injector.get(EditorRegistry)

    @ui.page("/")
    def _page() -> None:
        shell = AppShell(studio.session, registry)
        shells.append(shell)
        shell.render()

    await user.open("/")
    return shells[-1]


def _only(user: User, kind: type) -> Any:
    assert user.client is not None
    (element,) = [el for el in user.client.elements.values() if isinstance(el, kind)]
    return element


def keymap_listener(user: User) -> Any:
    """The page's key listener (``KeymapListener``)."""
    from haywire.ui.components.keymap import KeymapListener

    return _only(user, KeymapListener)


def client_keymap(user: User) -> dict[str, Any]:
    """The keymap the page's key listener resolves presses against (``Keymap.to_client``'s shape)."""
    return keymap_listener(user).props["keymap"]


def send_key(user: User, command_id: str, tab: str, *, position: Any = None, text: str = "") -> None:
    """Report a key press (or a paste) of ``command_id`` aimed at the tab ``tab``, as the key listener does.

    The listener sends ``hw-command`` with ``{"command_id", "binding_id", "position", "text"}``:
    ``position`` from the editor's pointer hook on a paste, ``text`` the pasted text.
    """
    send(
        user,
        keymap_listener(user),
        "hw-command",
        {"command_id": command_id, "binding_id": tab, "position": position, "text": text},
    )


def aim(user: User, tab: str) -> None:
    """Report a pointer-down in the tab ``tab``, as the key listener does when it moves the target."""
    send(user, keymap_listener(user), "hw-target", {"binding_id": tab})


def gate_mode(user: User) -> str:
    """The level mode the page's access gate blocks input below."""
    from haywire.ui.components.access_gate import AccessGate

    return str(_only(user, AccessGate).props["sessionMode"])


def status_texts(user: User) -> list[str]:
    """The texts the status bar shows: the row drawn on the ``--hw-statusbar-bg`` token."""
    assert user.client is not None
    (bar,) = [
        el
        for el in user.client.elements.values()
        if "var(--hw-statusbar-bg)" in str(el.style.get("background", ""))
    ]
    return [str(el.text) for el in bar.descendants() if isinstance(el, ui.label)]


def save_button(user: User) -> ui.button | None:
    """The top bar's *Save workspace layout* button, by its icon, or ``None`` when the page draws none."""
    assert user.client is not None
    found = [
        el
        for el in user.client.elements.values()
        if isinstance(el, ui.button) and el.props.get("icon") == hui.icon.save
    ]
    assert len(found) <= 1, "more than one Save button"
    return found[0] if found else None


def notices(user: User) -> list[str]:
    """The notices the page has shown (``ui.notify``), oldest first."""
    return list(user.notify.messages)
