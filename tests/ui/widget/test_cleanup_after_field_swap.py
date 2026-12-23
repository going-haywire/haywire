"""Regression: a widget must unsubscribe from the SAME DataField it subscribed to.

Promotion/demotion swaps the port's field underneath a live widget:
``bind_field`` points the port at the setting's shared cell; ``unbind_field``
(called by demote) recreates a fresh private field. A widget that re-reads
``self.port.data`` at cleanup would then ``-=`` its dispatch cb from the WRONG
event object and raise ``ValueError: list.remove(x): x not in list``.

BaseWidget captures the field at render and unsubscribes from that same object,
so cleanup stays symmetric across the swap.
"""

from __future__ import annotations

import logging

import pytest
from nicegui.testing import User

from haywire.barn.builtin.widgets.basic_widgets import NumberWidget
from tests.ui.widget._sync_fixtures import make_float_port
from tests.ui.widget.on_page import draw

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


async def test_cleanup_after_a_demote_releases_the_field_it_listened_to(
    user: User, caplog: pytest.LogCaptureFixture
) -> None:
    port = make_float_port()
    listened = port.data
    before = listened.on_changed.handler_size
    widget = await draw(user, lambda: NumberWidget(port))
    assert listened.on_changed.handler_size == before + 1

    port.unbind_field()  # what demote does: the port gets a fresh field of its own
    assert port.data is not listened

    with caplog.at_level(logging.WARNING):
        widget.cleanup()

    assert listened.on_changed.handler_size == before
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
