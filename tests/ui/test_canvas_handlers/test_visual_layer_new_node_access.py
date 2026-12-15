"""New Node and Clone to Library write into a library, so their request needs the admin tier.

The canvas menu offers neither below admin (``tests/graph_editor/test_new_node_entries.py``); the
handler refuses a request that arrives anyway, from a menu drawn before the tier fell. A real
graph editor (``tests/graph_editor/real_editor.py``) receives the request as the browser sends it,
and the test reads whether the wizard's popup opened and whether the user was told.
"""

from __future__ import annotations

import pytest

from haywire.core.access import AccessTier
from haywire.ui.components.graph.event_definitions import OpenNewNodeWizardEvent
from tests.graph_editor.real_editor import browser_sends, open_graph_editor
from tests.graph_editor.test_canvas_event_gating import _open_popups
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


def _new_node() -> OpenNewNodeWizardEvent:
    return OpenNewNodeWizardEvent(position={"x": 10, "y": 20})


@pytest.mark.parametrize("clone", [False, True], ids=["new node", "clone"])
async def test_below_admin_the_wizard_does_not_open_and_the_user_is_told(studio_user, studio, tier, clone):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    tier(AccessTier.EDIT)

    browser_sends(studio_user, OpenNewNodeWizardEvent(node_id=opened.nodes[0]) if clone else _new_node())

    assert await eventually(lambda: bool(studio_user.notify.messages)), "the user is told why"
    assert _open_popups(studio_user) == []


@pytest.mark.parametrize("clone", [False, True], ids=["new node", "clone"])
async def test_at_admin_the_wizard_opens(studio_user, studio, tier, clone):
    opened = await open_graph_editor(studio_user, studio, nodes=[_PRINT])
    opened.entry.graph.force_validation()
    tier(AccessTier.ADMIN)

    browser_sends(studio_user, OpenNewNodeWizardEvent(node_id=opened.nodes[0]) if clone else _new_node())

    assert await eventually(lambda: len(_open_popups(studio_user)) == 1)
    assert studio_user.notify.messages == []
