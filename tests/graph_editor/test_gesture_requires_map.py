"""The canvas in the browser takes each gesture's level mode from the server's handler table.

The browser refuses a gesture the table gives no mode (no entry, no mode reaches it), so every
gesture ``canvas.vue`` checks must have an entry. What the browser checks is read from its code:
the browser is outside the process, and a scan of ``canvas.vue`` sees every check without a browser
test per gesture. What the server pushes is read from a real graph editor's canvas
(``tests/graph_editor/real_editor.py``); which mode each gesture needs is the gate file's
(``test_canvas_event_gating.py``: ``test_the_browser_is_told_what_each_gesture_needs``).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from haywire.ui.components.graph import canvas as canvas_module
from tests.graph_editor.real_editor import canvas_of, open_graph_editor

pytestmark = pytest.mark.integration

CANVAS_VUE = Path(canvas_module.__file__).with_name("canvas.vue")
GRAPH_EVENTS_JS = CANVAS_VUE.with_name("generated") / "graph_events.js"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def _user_interaction_constants() -> dict[str, str]:
    """``GraphEvents.UserInteractions`` from the generated JS: constant name -> event type."""
    source = GRAPH_EVENTS_JS.read_text()
    block = re.search(r"UserInteractions: \{(.*?)\n  \}", source, re.S)
    assert block is not None
    return dict(re.findall(r"(\w+): '(\w+)'", block.group(1)))


def _checked_constants(source: str) -> list[str]:
    """The constant names the canvas resolves a gesture's mode requirement by."""
    calls = re.findall(r"_allows\(GraphEvents\.UserInteractions\.(\w+)\)", source)
    lookups = re.findall(r"gestureRequires\[GraphEvents\.UserInteractions\.(\w+)\]", source)
    return calls + lookups


@pytest.mark.anyio
async def test_every_gesture_the_canvas_checks_is_given_a_mode(studio_user, studio):
    constants = _user_interaction_constants()
    names = _checked_constants(CANVAS_VUE.read_text())
    assert names, "the canvas checks gestures"
    assert set(names) <= constants.keys(), "each check names a gesture the events module defines"
    opened = await open_graph_editor(studio_user, studio)

    given = canvas_of(studio_user, opened).props["gestureRequires"]

    assert {constants[name] for name in names} <= given.keys()


def test_the_canvas_names_every_checked_type_by_its_constant():
    """A gesture check by string literal (or any other expression) is not resolved above."""
    source = CANVAS_VUE.read_text()
    # Every call but the method's own definition, `_allows(eventType) {`.
    calls = re.findall(r"_allows\(([^)]*)\)(?!\s*\{)", source)
    calls = [arg for arg in calls if arg != "eventType"]
    assert calls
    assert all(arg.startswith("GraphEvents.UserInteractions.") for arg in calls), calls
    assert not re.search(r"gestureRequires\.\w+", source)
    assert not re.search(r"gestureRequires\[['\"]", source)
