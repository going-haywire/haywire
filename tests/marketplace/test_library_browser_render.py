"""The Marketplace list renders its groups, and selecting a row does not redraw it."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_interaction import UserInteraction
from nicegui.testing.user_simulation import user_simulation

from haybale_marketplace.editors.library_browser_editor import LibraryBrowserEditor
from haybale_marketplace.library_manager import LibraryManager
from haybale_marketplace.states.library_manager_state import LibraryManagerState
from haywire.api.workbench import LibraryCatalogChanged, SessionContext
from haywire.core.library.haybale import Haybale
from haywire.core.library.identity import LibraryIdentity
from haywire.core.library.info import LibraryInfo
from haywire.core.library.install_type import InstallType

pytestmark = pytest.mark.unit


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


def _installed(
    dist: str, label: str, *, enabled: bool, install_type: InstallType, folder: Path
) -> LibraryInfo:
    folder.mkdir(parents=True, exist_ok=True)
    return LibraryInfo(
        row=Haybale(name=dist, version="1.0.0", label=label),
        identity=LibraryIdentity(
            name=dist.replace("-", "_"), label=label, version="1.0.0", folder_path=str(folder)
        ),
        enabled=enabled,
        install_type=install_type,
    )


class _StubManager:
    """The three calls the list makes: what is installed, who depends on it, wrapping a catalogue row."""

    def __init__(self, installed: list[LibraryInfo]) -> None:
        self._installed = installed

    def list_installed(self) -> list[LibraryInfo]:
        return self._installed

    def get_installed_dependents(self, library_id: str) -> list[str]:
        return []

    entry_for_haybale = staticmethod(LibraryManager.entry_for_haybale)


def _harness(tmp_path: Path) -> tuple[LibraryBrowserEditor, Any]:
    workspace = tmp_path / "project"
    (workspace / ".haywire").mkdir(parents=True)
    # The project catalogue: a newer Ext Lib (the update arrow) and one library not installed.
    (workspace / ".haywire" / "marketplace.toml").write_text(
        "[[caches]]\n"
        'name = "haybale-ext"\n'
        'version = "2.0.0"\n'
        'label = "Ext Lib"\n'
        "\n"
        "[[caches]]\n"
        'name = "haybale-new"\n'
        'version = "0.3.0"\n'
        'label = "New Lib"\n'
    )
    elsewhere = tmp_path / "site-packages"
    manager = _StubManager(
        [
            # FOLDER libraries are framework-owned, so protected: REQUIRED.
            _installed(
                "haybale-core",
                "Core Lib",
                enabled=True,
                install_type=InstallType.FOLDER,
                folder=elsewhere / "core",
            ),
            _installed(
                "haybale-ext",
                "Ext Lib",
                enabled=True,
                install_type=InstallType.EDITABLE,
                folder=elsewhere / "ext",
            ),
            _installed(
                "haybale-off",
                "Off Lib",
                enabled=False,
                install_type=InstallType.EDITABLE,
                folder=elsewhere / "off",
            ),
        ]
    )
    session = MagicMock()
    context = SimpleNamespace(
        app=SimpleNamespace(workspace_root=str(workspace)),
        app_data={LibraryManagerState: SimpleNamespace(manager=manager)},
        session=session,
        active_library=None,
        active_component=None,
    )
    wrapper = MagicMock()
    wrapper.label = None
    return LibraryBrowserEditor(wrapper), context


async def _open(user: User, editor: LibraryBrowserEditor, context: Any) -> ui.column:
    holder: dict[str, ui.column] = {}

    @ui.page("/")
    def page() -> None:
        holder["container"] = ui.column()
        editor.draw(cast(SessionContext, context), holder["container"])

    await user.open("/")
    return holder["container"]


def _texts(container: ui.element) -> list[str]:
    return [el.text for el in container.descendants() if isinstance(el, ui.label)]


@pytest.mark.anyio
async def test_list_groups_libraries_and_flags_the_update(user: User, tmp_path: Path) -> None:
    editor, context = _harness(tmp_path)
    container = await _open(user, editor, context)

    texts = _texts(container)
    groups = ["REQUIRED", "ENABLED", "DISABLED", "AVAILABLE"]
    order = [t for t in texts if t in groups or t.endswith(" Lib")]
    assert order == [
        "REQUIRED",
        "Core Lib",
        "ENABLED",
        "Ext Lib",
        "DISABLED",
        "Off Lib",
        "AVAILABLE",
        "New Lib",
    ]

    # Only Ext Lib has a newer catalogue version.
    arrows = [
        el
        for el in container.descendants()
        if isinstance(el, ui.icon) and el.props.get("name") == "arrow_upward"
    ]
    assert len(arrows) == 1


@pytest.mark.anyio
async def test_a_filter_toggle_hides_its_group(user: User, tmp_path: Path) -> None:
    editor, context = _harness(tmp_path)
    container = await _open(user, editor, context)

    editor._toggle("disabled", MagicMock(), "orange", cast(SessionContext, context))

    texts = _texts(container)
    assert "DISABLED" not in texts
    assert "Off Lib" not in texts
    assert "ENABLED" in texts


@pytest.mark.anyio
async def test_selecting_a_row_sets_the_library_and_reveals_the_detail(user: User, tmp_path: Path) -> None:
    editor, context = _harness(tmp_path)
    container = await _open(user, editor, context)

    # The click handler sits on the list item's row, the innermost row holding the label.
    label = next(el for el in container.descendants() if isinstance(el, ui.label) and el.text == "Off Lib")
    rows = [el for el in container.descendants() if isinstance(el, ui.row) and label in el.descendants()]
    UserInteraction(user, {rows[-1]}, None).click()

    assert context.active_library is not None
    assert context.active_library.row.name == "haybale-off"
    context.session.publish.assert_called_once()


def test_the_list_redraws_on_catalogue_changes_only() -> None:
    """Selection is not a redraw trigger, so selecting a row keeps the list's scroll position."""
    signals = LibraryBrowserEditor._refresh_on_library_change._haywire_redraw_on  # type: ignore[attr-defined]
    assert signals == (LibraryCatalogChanged,)
