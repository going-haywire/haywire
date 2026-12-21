"""The haystack library's panel on the Barns tab, drawn by the session's Properties editor."""

from __future__ import annotations

import pytest
from nicegui import ui
from nicegui.elements.mixins.value_element import ValueElement

from haybale_haystack.panels.haystack_settings_panel import HaystackSettingsPanel
from haywire.barn.builtin.surfaces import BarnsSurface
from tests.graph_editor.real_editor import open_with_inspector
from tests.haystack.real_haystack import flip
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def test_the_panel_turns_the_flow_meters_off_and_offers_nothing_else(
    studio_user, studio, haystack, flow_meter_settings
):
    """The meters show until the user turns them off (``docs/guides/flow-meters.md``).

    The library's other settings (the last haystack, the untitled counter) are its bookkeeping.
    """
    _opened, inspector = await open_with_inspector(studio_user, studio)
    await inspector.show(studio_user, BarnsSurface.presentation.icon)
    assert await eventually(lambda: inspector.section(HaystackSettingsPanel) is not None)
    section = inspector.section(HaystackSettingsPanel)

    (switch,) = [
        el
        for el in section.descendants()
        if isinstance(el, ValueElement) and not isinstance(el, ui.expansion)
    ]
    assert switch.value is True
    flip(studio_user, switch)

    assert await eventually(lambda: flow_meter_settings.show is False)
