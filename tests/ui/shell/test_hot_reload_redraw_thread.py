"""A hot reload redraws on NiceGUI's event loop, whatever thread reports it (#325).

The library file watcher dispatches a reload on its own thread. A redraw run there changes NiceGUI
elements while the outbox iterates them on the event loop (``dictionary changed size during
iteration``), and the update batch is lost.

- **An editor.** The studio's real shell is drawn for a real session (``on_shell.py``), and its EDIT
  slot shows an editor of a library of the test's own, its own for each test (``editor_library``).
  The test rewrites the editor's module and reports it as the watcher does (``reload_editors``),
  from a worker thread or from the loop, as an install does. The editor records the thread each of
  its draws ran on, and draws its class's marker on the page.
- **A skin.** A real ``SkinRegistry`` and ``SkinFactory`` over a library under ``tmp_path``, with a
  node card's redraw of the test's own subscribed to the skin, as a card subscribes.

The thread is the process edge: nothing else is a double. The expected values come from #325 and
the docstring of ``EditorRegistry._notify_batch_event_subscribers``: "Subscribers may draw, so they
run on NiceGUI's event loop: called there ... the fan-out runs before this returns; called on
another thread (the library file watcher's), it runs on the loop later".
"""

from __future__ import annotations

import asyncio
import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.base import FileChangeEvent, FileEventType
from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from haywire.ui.skin.factory import SkinFactory
from haywire.ui.skin.registry import SkinRegistry
from haywire.ui.widget.factory import WidgetFactory
from haywire.ui.widget.registry import WidgetRegistry
from tests.ui.editors.on_editor import reload_editors
from tests.ui.slots.on_slot import EditorLibrary, binding, marks_in, panel_of
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT = SlotName.EDIT

_RECORD = "DRAWS: list = []  # each draw of the probe editor: its class's marker and its thread\n"

_PROBE = """\
import threading

from haywire.api.workbench import BaseEditor, OpenBehavior, SlotName, editor
from tests.ui.slots.on_slot import mark

from .record import DRAWS


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Probe")
class Probe(BaseEditor):
    MARKER = "{marker}"

    def draw(self, context, container):
        DRAWS.append((self.MARKER, threading.get_ident()))
        with container:
            mark(self.MARKER)
"""


async def _probe_on_the_page(user: Any, studio: Any, open_shell: Any, editor_library: Any) -> EditorLibrary:
    """Open the shell with the probe editor in front of the EDIT slot; return its library."""
    library = editor_library({"record": _RECORD, "probe": _PROBE.format(marker="original")})
    await open_shell()
    with user:
        studio.session.publish(Reveal(editor=library.editor("probe", "Probe")))
    assert _shown(user, library) == ["original"]
    return library


def _shown(user: Any, library: EditorLibrary) -> list[str]:
    """The markers the probe's tab shows."""
    return marks_in(panel_of(user, EDIT, binding(library.editor("probe", "Probe"))))


def _draws(library: EditorLibrary) -> list[tuple[str, int]]:
    return library.module("record").DRAWS


async def test_an_editor_reloaded_off_the_loop_redraws_on_the_loop(
    studio_user, studio, open_shell, editor_library
):
    library = await _probe_on_the_page(studio_user, studio, open_shell, editor_library)
    loop_thread = threading.get_ident()

    await asyncio.to_thread(reload_editors, library, "probe", _PROBE.format(marker="edited"))

    assert await eventually(lambda: _shown(studio_user, library) == ["edited"])
    assert [thread for marker, thread in _draws(library) if marker == "edited"] == [loop_thread]


async def test_an_editor_reloaded_on_the_loop_redraws_before_the_dispatch_returns(
    studio_user, studio, open_shell, editor_library
):
    """A reload the UI starts (an install) shows the new editor at once, as it did before #325."""
    library = await _probe_on_the_page(studio_user, studio, open_shell, editor_library)

    reload_editors(library, "probe", _PROBE.format(marker="edited"))

    assert _draws(library)[-1] == ("edited", threading.get_ident())
    assert _shown(studio_user, library) == ["edited"]


# =============================================================================
# A skin
# =============================================================================

_SKIN_PKG = "haybale_redraw_thread"

# The markers differ in length, so a .pyc written in the same second is never reused.
_SKIN_SOURCE = """\
from haywire.ui.skin.base import BaseSkin
from haywire.ui.skin.decorator import skin


@skin(label="Probe", registry_id="ProbeSkin")
class ProbeSkin(BaseSkin):
    MARKER = "{marker}"

    def render(self, main_card, wrapper, *, on_stage):
        raise NotImplementedError
"""


def _drop_skin_modules() -> None:
    # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
    for name in [m for m in list(sys.modules) if m == _SKIN_PKG or m.startswith(_SKIN_PKG + ".")]:
        del sys.modules[name]


@pytest.fixture
def skin_library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """A library with one skin, which the test rewrites; its modules are forgotten after."""
    root = tmp_path / "libs" / _SKIN_PKG
    (root / "skins").mkdir(parents=True)
    (root / "__init__.py").write_text("")
    (root / "skins" / "__init__.py").write_text("")
    skin_file = root / "skins" / "probe_skin.py"
    skin_file.write_text(_SKIN_SOURCE.format(marker="original"))
    monkeypatch.syspath_prepend(str(tmp_path / "libs"))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    _drop_skin_modules()
    identity = LibraryIdentity(label="Redraw", name="redraw", folder_path=str(root), module_name=_SKIN_PKG)
    yield SimpleNamespace(root=root, skin_file=skin_file, identity=identity)
    _drop_skin_modules()


async def test_a_skin_reloaded_off_the_loop_redraws_its_cards_on_the_loop(studio_user, skin_library) -> None:
    skin_registry = SkinRegistry()
    skin_registry.add_folder(str(skin_library.root / "skins"), skin_library.identity)
    factory = SkinFactory(skin_registry=skin_registry, widget_factory=WidgetFactory(WidgetRegistry()))
    (key,) = skin_registry.list_names()
    card_redraws: list[int] = []
    factory.add_factory_lifecycle_subscriber("n1", key, lambda: card_redraws.append(threading.get_ident()))
    loop_thread = threading.get_ident()
    skin_library.skin_file.write_text(_SKIN_SOURCE.format(marker="edited"))
    modified = FileChangeEvent(
        file_path=str(skin_library.skin_file),
        event_type=FileEventType.MODIFIED,
        library_identity=skin_library.identity,
        timestamp=time.time(),
    )

    try:
        await asyncio.to_thread(skin_registry.event_dispatcher, modified)
        assert await eventually(lambda: card_redraws)

        assert card_redraws == [loop_thread]
    finally:
        factory.cleanup()
