"""Revert to Macro and Forget Macro Origin name the macro in their notices, by its label.

A real graph editor (``tests/graph_editor/real_editor.py``) holds a modified instance of the
``Blur`` macro (the ``macros`` fixture), and receives each request as the browser sends it. The
rows that send them, and what each leaves of the card, are ``tests/graph_editor/test_group_verbs.py``'s.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.ui.components.graph.event_definitions import ForgetMacroOriginEvent, RevertToMacroEvent
from tests.graph_editor.real_editor import OpenGraph, browser_sends, open_graph_editor
from tests.graph_editor.test_group_verbs import _BLUR, _detached, _kind
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


async def _a_modified_instance(user: Any, studio: Any) -> tuple[OpenGraph, str]:
    """An editor over one detached placement of ``Blur``; the second item is its card's id."""
    opened = await open_graph_editor(user, studio, nodes=[_BLUR], prepare=_detached)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    assert _kind(opened) == "modified instance"
    (card,) = opened.entry.graph.node_wrappers
    return opened, card


def _names_the_macro_by_its_label(message: str) -> bool:
    return "Blur" in message and _BLUR not in message


@pytest.mark.parametrize(
    ("event", "kind"),
    [(RevertToMacroEvent, "placement"), (ForgetMacroOriginEvent, "plain Group")],
    ids=["revert", "forget"],
)
async def test_the_notice_names_the_macro(studio_user, studio, macros, event, kind):
    opened, card = await _a_modified_instance(studio_user, studio)

    browser_sends(studio_user, event(node_id=card))

    assert await eventually(lambda: _kind(opened) == kind)
    (told,) = studio_user.notify.messages
    assert _names_the_macro_by_its_label(told)
