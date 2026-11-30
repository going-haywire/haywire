"""Library Detail opens on context: one tab, which a second library reuses.

LibraryOverview declares ``opens=ON_CONTEXT``, so nothing opens it until a row of
the Marketplace list is selected. The first selection opens a single tab; selecting
another library switches the same tab rather than opening a second one. Driven
through the shell's reveal dispatch with the fake slots of
``tests/ui/test_reveal_on_context.py``, not a browser.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from haybale_marketplace.editors.library_browser_editor import LibraryBrowserEditor
from haybale_marketplace.editors.library_overview_editor import LibraryOverviewEditor
from haywire.core.library.haybale import Haybale
from haywire.core.library.identity import LibraryIdentity
from haywire.core.library.info import LibraryInfo
from haywire.core.library.install_type import InstallType
from haywire.core.signals import Reveal
from haywire.ui.app.shell import AppShell
from haywire.ui.editor.identity import OpenBehavior
from tests.ui.test_reveal_on_context import _FakeEditorRegistry, _FakeSession, _FakeTabbedSlot

pytestmark = pytest.mark.unit


def _lib(name: str) -> LibraryInfo:
    return LibraryInfo(
        row=Haybale(name=f"haybale-{name}", version="1.0.0", label=name),
        identity=LibraryIdentity(name=name, label=name, version="1.0.0"),
        enabled=True,
        install_type=InstallType.EDITABLE,
    )


def _shell() -> tuple[AppShell, _FakeTabbedSlot]:
    identity = LibraryOverviewEditor.class_identity
    registry = _FakeEditorRegistry({identity.registry_key: LibraryOverviewEditor})
    shell = AppShell(session=cast(Any, _FakeSession()), editor_registry=cast(Any, registry))
    slot = _FakeTabbedSlot(identity.default_slot)
    shell._managed_slots[cast(Any, identity.default_slot)] = slot
    return shell, slot


def test_library_overview_declares_on_context():
    assert LibraryOverviewEditor.class_identity.opens is OpenBehavior.ON_CONTEXT


def test_first_selection_opens_one_tab_and_a_second_library_reuses_it():
    shell, slot = _shell()
    # The browser's selection publishes Reveal; route it into the shell as the bus would.
    session = MagicMock()
    session.publish.side_effect = lambda signal: shell._reveal_editor(signal)
    context = SimpleNamespace(session=session, active_library=None, active_component=None)
    browser = LibraryBrowserEditor(MagicMock())
    key = LibraryOverviewEditor.class_identity.registry_key

    assert slot.bindings == []  # on context: nothing opened before a selection

    browser._select_library(_lib("first"), cast(Any, context))
    assert [b.editor_key for b in slot.bindings] == [key]
    assert slot.active_key == key
    assert context.active_library.identity.name == "first"

    browser._select_library(_lib("second"), cast(Any, context))
    assert [b.editor_key for b in slot.bindings] == [key]
    assert slot.active_key == key
    assert context.active_library.identity.name == "second"

    published = [call.args[0] for call in session.publish.call_args_list]
    assert all(isinstance(s, Reveal) and s.binding_id is None for s in published)
