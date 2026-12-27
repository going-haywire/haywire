"""The Properties editor redraws its panels when a signal one of them names arrives, for as long as it lives.

A panel declares ``redraw_on=``; the Properties editor, a long-lived host, redraws its panels when
one of those signals is published on its session (``PropertiesEditor.draw``, the panel canon's
*Rules*). Once the editor is gone (its window closed, or its class reloaded) the signal redraws
nothing of it. The subscription mechanics (the signal union over a ``hosts=`` tree, the catalog's
changes, coalescing) are ``tests/ui/panel/test_redraw_coordinator.py``'s.

The editor is the studio's, drawn in the context slot of a real session beside a graph editor
(``real_editor.open_with_inspector``). Its panel is a library of the test's own in the app's panel
registry (``conftest.panels_in_the_app``); the signal is that library's, published on the
session's own bus, as a panel's code publishes it. What the panel shows is its mark
(``on_panels.mark``): the value of the library's ``SHOWN``, read at each draw.
"""

from __future__ import annotations

import asyncio
import sys
import textwrap
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing import User

from haywire.core.graph.scheduler import LoopScheduler
from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.events import FileChangeEvent, FileEventType
from haywire.ui.app.tab_slot import TabSlot
from haywire.ui.editor.registry import EditorRegistry
from tests.graph_editor.real_editor import Inspector, Studio, open_with_inspector
from tests.ui.panel.on_panels import LIBRARY_PRELUDE, PanelLibrary, drawn
from tests.ui.properties_editor.conftest import panels_in_the_app
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ICON = "hw_test_redraw_tab"

_PANELS = (
    LIBRARY_PRELUDE
    + f"""
from dataclasses import dataclass

from haywire.ui.surface import Presentation

SHOWN = ["first"]  # what the panel shows, read at each draw
DRAWS = []  # one entry per draw


@dataclass(frozen=True)
class ValueChanged(Signal):
    pass


@dataclass(frozen=True)
class Unrelated(Signal):
    pass


class RedrawTab(Surface):
    id = surface_id("redraw")
    presentation = Presentation(label="Redraw", icon="{_ICON}")


@panel(surface=RedrawTab, label="Shows Value", redraw_on=(ValueChanged,), requires=AccessTier.VIEW)
class ShowsValue(BasePanel):
    def draw(self, ctx, layout):
        DRAWS.append(SHOWN[0])
        with layout:
            mark(SHOWN[0])
"""
)

# A Properties editor of a library of its own, so that the test can reload its class.
_PROBE_EDITOR = """\
from haybale_studio.editors.properties_editor import PropertiesEditor
from haywire.api.workbench import AccessTier, SlotName, editor


@editor(label="Probe Properties", default_slot=SlotName.CONTEXT, requires=AccessTier.VIEW, hidden=True)
class ProbeProperties(PropertiesEditor):
    pass
"""


@pytest.fixture(scope="module")
def lib(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[PanelLibrary]:
    """The test's panel, its surface and its signals, in the app's panel registry for the file."""
    with panels_in_the_app(library_system, tmp_path_factory, {"values": _PANELS}) as written:
        yield written


@pytest.fixture
def values(lib: PanelLibrary) -> Iterator[Any]:
    """The library's module, its ``SHOWN`` set back to ``first`` and its draws forgotten after each test."""
    module = lib.module("values")
    yield module
    module.SHOWN[:] = ["first"]
    module.DRAWS.clear()


class _ProbeEditor:
    """``ProbeProperties``'s library in the app's editor registry; ``reload`` is its file saved again."""

    def __init__(self, registry: EditorRegistry, root: Path) -> None:
        self.registry = registry
        self.package = f"haybale_propstest_{uuid.uuid4().hex[:12]}"
        self.folder = root / self.package / "editors"
        self.folder.mkdir(parents=True)
        (root / self.package / "__init__.py").write_text("")
        (self.folder / "__init__.py").write_text("")
        self.file = self.folder / "probe.py"
        self.file.write_text(textwrap.dedent(_PROBE_EDITOR))
        self.identity = LibraryIdentity(
            name=self.package,
            label=self.package,
            folder_path=str(root / self.package),
            module_name=self.package,
        )
        registry.add_folder(str(self.folder), self.identity)

    @property
    def cls(self) -> Any:
        return sys.modules[f"{self.package}.editors.probe"].ProbeProperties

    def reload(self) -> None:
        """Save the file again and hand the registry its change, as the library's file watcher does."""
        self.file.write_text(self.file.read_text() + "\n# saved again\n")
        self.registry.event_dispatcher(
            FileChangeEvent(str(self.file), FileEventType.MODIFIED, self.identity, time.time())
        )

    def remove(self) -> None:
        self.registry.remove_folder(str(self.folder), self.identity)
        # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
        for module in [m for m in list(sys.modules) if m.startswith(self.package)]:
            del sys.modules[module]


@pytest.fixture
def probe_editor(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[_ProbeEditor]:
    """``ProbeProperties``, a Properties editor in a library of its own, in the app's editor registry.

    Taken first by its test, so it outlives the studio: the editors are cleaned up before their
    class leaves the registry.
    """
    with pytest.MonkeyPatch.context() as monkeypatch:
        root = tmp_path_factory.mktemp("editors")
        monkeypatch.syspath_prepend(str(root))
        probe = _ProbeEditor(library_system.injector.get(EditorRegistry), root)
        try:
            yield probe
        finally:
            probe.remove()


async def _shown(user: User, studio: Studio, beside: Any = None) -> Inspector:
    """Open the Properties editor (or ``beside``) and show the test's tab; check what it shows first."""
    _opened, inspector = await open_with_inspector(user, studio, beside=beside)
    await inspector.show(user, _ICON)
    assert drawn(inspector.panel) == ["first"]
    return inspector


async def _a_turn_of_the_loop() -> None:
    """Wait until every redraw asked for so far has run: the redraw runs on the same scheduler, earlier."""
    done = asyncio.Event()
    LoopScheduler().schedule(0, done.set)
    await asyncio.wait_for(done.wait(), timeout=5)


def _context_slot(studio: Studio) -> TabSlot:
    (slot,) = [drawn_in for drawn_in in studio.windows if isinstance(drawn_in, TabSlot)]
    return slot


async def test_a_signal_a_panel_names_redraws_it_with_what_it_now_shows(values, user, studio) -> None:
    inspector = await _shown(user, studio)

    values.SHOWN[0] = "second"
    studio.session.publish(values.ValueChanged())

    assert await eventually(lambda: drawn(inspector.panel) == ["second"]), drawn(inspector.panel)


async def test_a_signal_no_panel_names_redraws_nothing(values, user, studio) -> None:
    inspector = await _shown(user, studio)

    values.SHOWN[0] = "second"
    studio.session.publish(values.Unrelated())
    await _a_turn_of_the_loop()

    assert drawn(inspector.panel) == ["first"]


async def test_once_its_window_is_closed_the_editor_redraws_nothing(values, user, studio) -> None:
    """The shell cleans a closed window's slots up; the editor's subscriptions go with it."""
    await _shown(user, studio)
    _context_slot(studio).cleanup()
    draws = len(values.DRAWS)

    values.SHOWN[0] = "second"
    studio.session.publish(values.ValueChanged())
    await _a_turn_of_the_loop()

    assert len(values.DRAWS) == draws


async def test_a_reloaded_editor_class_leaves_one_editor_redrawing(
    probe_editor, values, user, studio
) -> None:
    """After a reload the new instance redraws on the signal, and the old one, cleaned up, does not.

    An old instance left subscribed would answer the signal too: its panels are gone from the
    page, so it asks its wrapper to redraw, a second draw for one signal.
    """
    inspector = await _shown(user, studio, beside=probe_editor.cls)
    before = probe_editor.cls

    probe_editor.reload()
    assert probe_editor.cls is not before
    await inspector.show(user, _ICON)  # the new instance opens on the default tab
    assert drawn(inspector.panel) == ["first"]
    draws = len(values.DRAWS)

    values.SHOWN[0] = "second"
    studio.session.publish(values.ValueChanged())
    assert await eventually(lambda: drawn(inspector.panel) == ["second"]), drawn(inspector.panel)
    await _a_turn_of_the_loop()

    assert values.DRAWS[draws:] == ["second"]
