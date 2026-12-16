"""A hot reload redraws on NiceGUI's event loop, whatever thread reports it (#325).

The library file watcher dispatches a reload on its own thread. A redraw run there
changes NiceGUI elements while the outbox iterates them on the event loop
(``dictionary changed size during iteration``), and the update batch is lost. These
tests drive a real ``EditorRegistry`` and ``SkinRegistry`` over a library under
``tmp_path``, an editor in a real slot on a simulated page, and report each reload
from a worker thread, as the watcher does, or from the loop, as an install does.
"""

from __future__ import annotations

import asyncio
import sys
import threading
import time
from collections.abc import AsyncGenerator, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.base import FileChangeEvent, FileEventType
from haywire.ui.app.tab_slot import TabSlot
from haywire.ui.editor.identity import SlotName
from haywire.ui.editor.registry import EditorRegistry
from haywire.ui.skin.factory import SkinFactory
from haywire.ui.skin.registry import SkinRegistry
from haywire.ui.widget.factory import WidgetFactory
from haywire.ui.widget.registry import WidgetRegistry
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.unit, pytest.mark.anyio]

_PKG = "haybale_redraw_thread"

# The markers differ in length, so a .pyc written in the same second is never reused.
_EDITOR_SOURCE = """\
import threading

from nicegui import ui

from haywire.ui.editor.base import BaseEditor
from haywire.ui.editor.decorator import editor
from haywire.ui.editor.identity import SlotName
from {pkg}.record import DRAWS


@editor(registry_id="probe", label="Probe", default_slot=SlotName.EDIT)
class ProbeEditor(BaseEditor):
    MARKER = "{marker}"

    def draw(self, context, container):
        DRAWS.append((self.MARKER, threading.get_ident()))
        with container:
            ui.label(self.MARKER)
"""

_SKIN_SOURCE = """\
from haywire.ui.skin.base import BaseSkin
from haywire.ui.skin.decorator import skin


@skin(label="Probe", registry_id="ProbeSkin")
class ProbeSkin(BaseSkin):
    MARKER = "{marker}"

    def render(self, main_card, wrapper, *, on_stage):
        raise NotImplementedError
"""

_ALLOW_ALL_SESSION = SimpleNamespace(context=SimpleNamespace(can_access=lambda required: True))


def _drop_modules() -> None:
    for name in [m for m in sys.modules if m == _PKG or m.startswith(_PKG + ".")]:
        del sys.modules[name]


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[SimpleNamespace]:
    """A library with one editor and one skin; each test rewrites one of them."""
    root = tmp_path / "libs" / _PKG
    for folder in ("editors", "skins"):
        (root / folder).mkdir(parents=True)
        (root / folder / "__init__.py").write_text("")
    (root / "__init__.py").write_text("")
    (root / "record.py").write_text("DRAWS: list = []\n")
    editor_file = root / "editors" / "probe.py"
    editor_file.write_text(_EDITOR_SOURCE.format(pkg=_PKG, marker="original"))
    skin_file = root / "skins" / "probe_skin.py"
    skin_file.write_text(_SKIN_SOURCE.format(marker="original"))

    monkeypatch.syspath_prepend(str(tmp_path / "libs"))
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    _drop_modules()
    identity = LibraryIdentity(label="Redraw", name="redraw", folder_path=str(root), module_name=_PKG)
    yield SimpleNamespace(root=root, editor_file=editor_file, skin_file=skin_file, identity=identity)
    _drop_modules()


def _modified(path: Path, identity: LibraryIdentity) -> FileChangeEvent:
    return FileChangeEvent(
        file_path=str(path),
        event_type=FileEventType.MODIFIED,
        library_identity=identity,
        timestamp=time.time(),
    )


def _draws() -> list[tuple[str, int]]:
    """Each draw of the probe editor: its class's marker and the thread it ran on."""
    return sys.modules[f"{_PKG}.record"].DRAWS


async def _open_probe_editor(user: User, library: SimpleNamespace) -> EditorRegistry:
    """Show the probe editor, active, in a slot on the page; return its registry."""
    registry = EditorRegistry()
    registry.add_folder(str(library.root / "editors"), library.identity)
    (key,) = registry.list_names()
    editor_cls = registry.get_by_key(key)
    slot = TabSlot(
        session=cast(Any, _ALLOW_ALL_SESSION), name=SlotName.EDIT, registry=registry, bar_place="top"
    )

    @ui.page("/")
    def page() -> None:
        slot.add_binding(editor_key=key, editor_cls=cast(Any, editor_cls), activate=True)
        with ui.column() as box:
            slot.render(box)

    await user.open("/")
    await user.should_see("original")
    return registry


async def test_an_editor_reloaded_off_the_loop_redraws_on_the_loop(user: User, library) -> None:
    registry = await _open_probe_editor(user, library)
    loop_thread = threading.get_ident()
    library.editor_file.write_text(_EDITOR_SOURCE.format(pkg=_PKG, marker="edited"))

    await asyncio.to_thread(registry.event_dispatcher, _modified(library.editor_file, library.identity))
    await eventually(lambda: any(marker == "edited" for marker, _ in _draws()))

    assert [thread for marker, thread in _draws() if marker == "edited"] == [loop_thread]
    await user.should_see("edited")


async def test_an_editor_reloaded_on_the_loop_redraws_before_the_dispatch_returns(
    user: User, library
) -> None:
    """A reload the UI starts (an install) shows the new editor at once, as it did before #325."""
    registry = await _open_probe_editor(user, library)
    library.editor_file.write_text(_EDITOR_SOURCE.format(pkg=_PKG, marker="edited"))

    registry.event_dispatcher(_modified(library.editor_file, library.identity))

    assert _draws()[-1] == ("edited", threading.get_ident())


async def test_a_skin_reloaded_off_the_loop_redraws_its_cards_on_the_loop(user: User, library) -> None:
    skin_registry = SkinRegistry()
    skin_registry.add_folder(str(library.root / "skins"), library.identity)
    factory = SkinFactory(skin_registry=skin_registry, widget_factory=WidgetFactory(WidgetRegistry()))
    (key,) = skin_registry.list_names()
    card_redraws: list[int] = []
    factory.add_factory_lifecycle_subscriber("n1", key, lambda: card_redraws.append(threading.get_ident()))
    loop_thread = threading.get_ident()
    library.skin_file.write_text(_SKIN_SOURCE.format(marker="edited"))

    try:
        await asyncio.to_thread(
            skin_registry.event_dispatcher, _modified(library.skin_file, library.identity)
        )
        await eventually(lambda: card_redraws)

        assert card_redraws == [loop_thread]
    finally:
        factory.cleanup()
