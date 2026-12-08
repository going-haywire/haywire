"""Account chrome — the footer region, the identity label, the presence row."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import MagicMock

from nicegui import Client


def _noop_page() -> None:  # registration target for a headless Client
    pass


def test_footer_renderer_is_invoked_during_bar_render(monkeypatch):
    from nicegui import ui

    from haywire.ui.app.icon_slot import IconSlot

    session = MagicMock()
    session.context.can_access.return_value = True
    slot = IconSlot(session=session, name="action", registry=MagicMock())

    called = []
    slot.set_footer(lambda: called.append(True))
    slot._bindings = []

    client = Client(cast(Any, _noop_page), request=None)
    with client, ui.column():
        slot._render_bar_contents()

    assert called == [True]
