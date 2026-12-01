"""The Marketplace list renders its groups and row buttons; selecting a row does not redraw it."""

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
from haywire.api.workbench import LibraryCatalogChanged, SessionContext, hui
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
    """The calls the list makes: what is installed, the dependency questions, wrapping a catalogue row.

    ``registry`` records the verbs a row button runs.
    """

    def __init__(self, installed: list[LibraryInfo]) -> None:
        self._installed = installed
        self.registry = MagicMock()

    def list_installed(self) -> list[LibraryInfo]:
        return self._installed

    def get_installed_dependents(self, library_id: str) -> list[LibraryInfo]:
        return []

    def get_missing_dependencies(self, library_id: str, require_enabled: bool) -> list[str]:
        return []

    def get_missing_dependencies_for_package(self, pkg: Haybale, *, require_enabled: bool) -> list[str]:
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


def _row_of(container: ui.element, label: str) -> ui.row:
    """The list item showing *label*: the innermost row holding that label."""
    target = next(el for el in container.descendants() if isinstance(el, ui.label) and el.text == label)
    rows = [el for el in container.descendants() if isinstance(el, ui.row) and target in el.descendants()]
    return rows[-1]


def _row_buttons(container: ui.element, label: str) -> dict[str, ui.button]:
    """The row's buttons by icon name."""
    return {
        str(el.props.get("icon")): el
        for el in _row_of(container, label).descendants()
        if isinstance(el, ui.button)
    }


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

    # Only Ext Lib has a newer catalogue version, and its arrow is the Update button.
    arrows = [
        el
        for el in container.descendants()
        if isinstance(el, ui.button) and el.props.get("icon") == hui.icon.update
    ]
    assert len(arrows) == 1
    assert arrows[0] in _row_of(container, "Ext Lib").descendants()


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

    UserInteraction(user, {_row_of(container, "Off Lib")}, None).click()

    assert context.active_library is not None
    assert context.active_library.row.name == "haybale-off"
    context.session.publish.assert_called_once()


def test_the_list_reacts_to_catalogue_changes_only_and_never_redraws_whole() -> None:
    """Selection is no trigger, and a catalogue change re-renders only the rows: the scroll area stays."""
    handler = LibraryBrowserEditor._refresh_on_library_change
    assert handler._haywire_react_on == (LibraryCatalogChanged,)  # type: ignore[attr-defined]
    assert not hasattr(handler, "_haywire_redraw_on")


@pytest.mark.anyio
async def test_a_catalogue_change_rerenders_the_rows_in_the_same_scroll_area(
    user: User, tmp_path: Path
) -> None:
    editor, context = _harness(tmp_path)
    container = await _open(user, editor, context)
    scroll = next(el for el in container.descendants() if isinstance(el, ui.scroll_area))
    manager = context.app_data[LibraryManagerState].manager
    manager._installed = [lib for lib in manager.list_installed() if lib.row.name != "haybale-off"]

    with user._client:
        editor._refresh_on_library_change(cast(SessionContext, context), LibraryCatalogChanged())

    assert scroll in container.descendants()
    assert "Off Lib" not in _texts(container)


@pytest.mark.anyio
async def test_each_group_offers_its_buttons(user: User, tmp_path: Path) -> None:
    editor, context = _harness(tmp_path)
    container = await _open(user, editor, context)

    assert set(_row_buttons(container, "Core Lib")) == set()
    assert set(_row_buttons(container, "Ext Lib")) == {hui.icon.update, hui.icon.pause, hui.icon.delete}
    assert set(_row_buttons(container, "Off Lib")) == {hui.icon.resume, hui.icon.delete}
    assert set(_row_buttons(container, "New Lib")) == {hui.icon.download}


@pytest.mark.anyio
async def test_row_enable_runs_the_verb_and_does_not_select_the_row(user: User, tmp_path: Path) -> None:
    editor, context = _harness(tmp_path)
    container = await _open(user, editor, context)
    enable = _row_buttons(container, "Off Lib")[hui.icon.resume]

    # click.stop keeps the press off the row, whose click selects the library.
    assert [listener.type for listener in enable._event_listeners.values()] == ["click.stop"]
    UserInteraction(user, {enable}, None).trigger("click.stop")

    context.app_data[LibraryManagerState].manager.registry.enable_library.assert_called_once_with(
        "haybale_off"
    )
    assert context.active_library is None
    published = [call.args[0] for call in context.session.publish.call_args_list]
    assert [type(signal) for signal in published] == [LibraryCatalogChanged]


@pytest.mark.anyio
async def test_a_row_action_leaves_another_selected_library_alone(user: User, tmp_path: Path) -> None:
    editor, context = _harness(tmp_path)
    container = await _open(user, editor, context)
    manager = context.app_data[LibraryManagerState].manager
    ext = next(lib for lib in manager.list_installed() if lib.row.name == "haybale-ext")
    context.active_library = ext

    UserInteraction(user, {_row_buttons(container, "Off Lib")[hui.icon.resume]}, None).trigger("click.stop")

    assert context.active_library is ext


class _StubMarketplace:
    """The marketplace state calls the callout and the rows make."""

    def __init__(self, *, subscribed: bool, malformed: bool = False) -> None:
        self.subscribed = subscribed
        self.global_marketplace_error = "bad toml" if malformed else None
        self.last_report = None
        self.prefixes: list[str] = []

    def is_subscribed_to(self, url_prefix: str) -> bool:
        self.prefixes.append(url_prefix)
        return self.subscribed

    def get_global(self) -> None:
        return None


def _with_marketplace(context: Any, marketplace: _StubMarketplace) -> Any:
    from haybale_marketplace.states.marketplace_state import MarketplaceState

    context.app_data[MarketplaceState] = marketplace
    return context


_CALLOUT = "going-haywire curated marketplace"


@pytest.mark.anyio
async def test_the_curated_callout_shows_while_unsubscribed(user: User, tmp_path: Path) -> None:
    from haybale_marketplace.config import CURATED_FEED_BASE

    editor, context = _harness(tmp_path)
    marketplace = _StubMarketplace(subscribed=False)
    container = await _open(user, editor, _with_marketplace(context, marketplace))

    texts = _texts(container)
    # Between the header and the filter row.
    assert texts.index("Marketplace") < texts.index(_CALLOUT) < texts.index("Show:")
    assert marketplace.prefixes == [CURATED_FEED_BASE]
    links = [el for el in container.descendants() if isinstance(el, ui.link)]
    assert [(link.text, link.props["href"]) for link in links] == [
        ("About the channels ↗", "https://going-haywire.github.io/marketplace/")
    ]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("subscribed", "malformed"), [(True, False), (False, True)], ids=["subscribed", "malformed"]
)
async def test_the_curated_callout_hides_when_subscribed_or_unreadable(
    user: User, tmp_path: Path, subscribed: bool, malformed: bool
) -> None:
    editor, context = _harness(tmp_path)
    marketplace = _StubMarketplace(subscribed=subscribed, malformed=malformed)
    container = await _open(user, editor, _with_marketplace(context, marketplace))

    assert _CALLOUT not in _texts(container)


@pytest.mark.anyio
async def test_the_curated_callout_goes_on_the_catalogue_change_after_subscribing(
    user: User, tmp_path: Path
) -> None:
    editor, context = _harness(tmp_path)
    marketplace = _StubMarketplace(subscribed=False)
    container = await _open(user, editor, _with_marketplace(context, marketplace))
    assert _CALLOUT in _texts(container)

    marketplace.subscribed = True
    with user._client:
        editor._refresh_on_library_change(cast(SessionContext, context), LibraryCatalogChanged())

    assert _CALLOUT not in _texts(container)


@pytest.mark.anyio
async def test_subscribe_opens_add_source_prefilled_and_returns_the_probe(
    user: User, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The click handler returns the probe's coroutine rather than scheduling it (the stepper trap)."""
    from haybale_marketplace.config import CURATED_STABLE_URL
    from haybale_marketplace.editors import library_browser_editor as module

    editor, context = _harness(tmp_path)
    container = await _open(user, editor, _with_marketplace(context, _StubMarketplace(subscribed=False)))
    opened: list[dict[str, Any]] = []
    probed: list[object] = []
    flow = object()

    def _show(target: object, **kwargs: Any) -> object:
        opened.append(kwargs)
        return flow

    async def _probe() -> None:
        probed.append(flow)

    monkeypatch.setattr(module, "build_target", lambda c: object())
    monkeypatch.setattr(module, "show_add_source_flow", _show)
    monkeypatch.setattr(module, "probe_initial_input", lambda f: _probe())

    result = editor._on_subscribe_curated_click(cast(SessionContext, context))
    assert opened[0]["initial_input"] == CURATED_STABLE_URL
    assert probed == []  # returned, not scheduled
    assert result is not None
    await result
    assert probed == [flow]
    assert any(isinstance(el, ui.button) and el.text == "Subscribe" for el in container.descendants())
