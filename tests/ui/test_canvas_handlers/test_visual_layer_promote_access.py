"""Save new Macro… writes into a library, so its request needs the admin tier.

The selection menu offers it only at admin (``tests/graph_editor/test_group_verbs.py``); the
handler refuses a request that arrives anyway, from a menu drawn before the tier fell. A real
graph editor (``tests/graph_editor/real_editor.py``) over a Group receives the request as the
browser sends it, and the test reads whether the flow's popup opened and whether the user was told.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui

from haywire.core.access import AccessTier
from haywire.ui.components.graph.event_definitions import PromoteToMacroEvent
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.graph_editor.test_group_verbs import _grouped
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


async def _a_group(user: Any, studio: Any) -> tuple[OpenGraph, str]:
    """An editor over one Group (two nodes collapsed); the second item is its card's id."""
    opened = await open_graph_editor(user, studio, nodes=[_PRINT, _PRINT], prepare=_grouped)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    (card,) = opened.entry.graph.node_wrappers
    return opened, card


async def test_below_admin_the_flow_does_not_open_and_the_user_is_told(studio_user, studio, tier):
    _opened, card = await _a_group(studio_user, studio)
    tier(AccessTier.EDIT)

    browser_sends(studio_user, PromoteToMacroEvent(node_id=card))

    assert await eventually(lambda: bool(studio_user.notify.messages)), "the user is told why"
    assert _open_popups(studio_user) == []


async def test_at_admin_the_flow_opens_over_the_group(studio_user, studio, tier):
    _opened, card = await _a_group(studio_user, studio)
    tier(AccessTier.ADMIN)

    browser_sends(studio_user, PromoteToMacroEvent(node_id=card))

    assert await eventually(lambda: len(_open_popups(studio_user)) == 1)
    (flow,) = _open_popups(studio_user)
    assert any(isinstance(el, ui.input) for el in flow.descendants())  # the macro's name
