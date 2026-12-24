"""The ADMIN Volumes editor: compact rows, edit/view and add modals writing through VolumeStore.

Also its two signals: ``RevealAddVolume`` opens the Add modal filled in, and
``VolumesChanged`` redraws the rows.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_studio.editors.volumes_editor import VolumesEditor
from haybale_studio.states.volumes_state import VolumesState
from haywire.core.access import AccessTier
from haywire.core.di import context as di_context
from haywire.core.signals import RevealAddVolume, SignalDispatcher, SignalPeer, VolumesChanged
from haywire.core.volumes import (
    BUILT_IN_KEYS,
    EXAMPLES_KEY,
    PROJECT_KEY,
    VolumeEntry,
    VolumeStore,
    set_volume_store,
    user_volume_key,
    volume_location,
)
from haywire.ui import elements as hui
from haywire.ui.app.icon_slot import IconSlot
from haywire.ui.app.shell import AppShell
from haywire.ui.editor.identity import SlotName
from tests.ui.dialog_buttons import dismiss

pytestmark = pytest.mark.unit


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.fixture
def no_project(monkeypatch: pytest.MonkeyPatch) -> None:
    """No project is open, whatever the worker holds; ``project`` opens one (#410).

    The project volume's location is the ambient workspace root, which a fixture of wider scope
    (the farmhand server) or an earlier test of the worker can leave set. The module global has no
    public reset; monkeypatch puts the previous value back after the test.
    """
    monkeypatch.setattr(di_context, "_workspace_root", None)


@pytest.fixture
def store(tmp_path: Path, no_project: None) -> Iterator[VolumeStore]:
    s = VolumeStore(tmp_path / "volumes.toml")
    set_volume_store(s)
    yield s
    set_volume_store(None)


MODELS = "haybale-models:volume:models"
SCANS = "user:volume:scans"


def _fresh(store: VolumeStore) -> dict[str, VolumeEntry]:
    return {e.key: e for e in VolumeStore(store.path).entries() if e.key not in BUILT_IN_KEYS}


def _scans(store: VolumeStore, location: Path) -> None:
    store.add(SCANS, label="Scans", description="Scanner drive", location=location)


def _store_message(write: Callable[[], object]) -> str:
    """Return the message the store refuses *write* with, the text the modal passes through."""
    try:
        write()
    except Exception as exc:  # what the editor catches: ValueError, or an unreadable file
        return str(exc)
    raise AssertionError("the store accepted the write")


def _context(*, can_admin: bool = True, pending: RevealAddVolume | None = None) -> MagicMock:
    """A session context with the editor's ``VolumesState``, optionally holding an Add request."""
    context = MagicMock()
    context.can_admin.return_value = can_admin
    state = VolumesState()
    state.session = lambda: SimpleNamespace(publish=lambda _signal: None)  # type: ignore[assignment]
    state.pending_add = pending
    context.data = {VolumesState: state}
    return context


async def _open(
    user: User, *, can_admin: bool = True, pending: RevealAddVolume | None = None
) -> tuple[VolumesEditor, MagicMock]:
    """Draw the editor on a page; return it and its context."""
    drawn: list[tuple[VolumesEditor, MagicMock]] = []

    @ui.page("/")
    def page() -> None:
        context = _context(can_admin=can_admin, pending=pending)
        editor = VolumesEditor(MagicMock())
        editor.draw(context, ui.column())
        drawn.append((editor, context))

    await user.open("/")
    return drawn[0]


async def _type(user: User, marker: str, text: str) -> None:
    el: ui.input = user.find(marker=marker).elements.pop()  # type: ignore[assignment]
    el.set_value(text)


def _one(user: User, marker: str) -> Any:
    elements = user.find(marker=marker).elements
    assert len(elements) == 1, f"{marker}: {len(elements)} elements"
    return next(iter(elements))


def _dialog_open(user: User) -> bool:
    return bool(_one(user, "volume-dialog").value)


def test_requires_admin() -> None:
    from haywire.core.access import required_tier

    assert VolumesEditor.class_identity.requires is AccessTier.ADMIN
    # The slot filter (`Slot._editor_accessible`) asks `can_access(required_tier(cls))`.
    required = required_tier(VolumesEditor)
    assert AccessTier.ADMIN.satisfies(required)
    assert not AccessTier.EDIT.satisfies(required)
    assert not AccessTier.VIEW.satisfies(required)


def test_has_its_own_icon() -> None:
    assert VolumesEditor.class_identity.icon == hui.icon.volumes
    assert hui.icon.volumes != hui.icon.haystack


@pytest.mark.anyio
async def test_header_carries_the_title_and_the_add_button(user: User, store: VolumeStore) -> None:
    await _open(user)
    await user.should_see(marker="volume-add")
    await user.should_not_see(marker="volume-add-name")  # no inline add form


@pytest.mark.anyio
async def test_a_row_is_the_label_over_a_fitted_location_line(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    target = tmp_path / "not-there-yet"
    store.add(MODELS, label="Models", description="", location=target)
    await _open(user)
    await user.should_see("Models")
    line = _one(user, "volume-location-models")
    assert line.props["title"] == str(target)
    assert "hw-path-fit" in line.classes
    await user.should_see(marker="volume-missing-models")
    await user.should_not_see(MODELS)  # the key is a detail, not a row line


@pytest.fixture
def left_open(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A project an earlier test of the worker left open: set before ``store``, put back after."""
    monkeypatch.setattr(di_context, "_workspace_root", tmp_path / "earlier")


@pytest.mark.anyio
async def test_with_no_project_open_the_project_row_is_undefined_whatever_ran_before(
    left_open: None, user: User, store: VolumeStore
) -> None:
    """The row shows *undefined* even after an earlier test left a workspace root set (#410).

    ``left_open`` comes first, so its root is the one ``store`` finds.
    """
    await _open(user)
    await user.should_see(marker="volume-undefined-project")


@pytest.mark.anyio
async def test_the_row_button_edits_a_stored_volume_and_views_project(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    _scans(store, tmp_path)
    await _open(user)
    assert _one(user, "volume-open-scans").props["icon"] == hui.icon.edit
    assert _one(user, "volume-open-project").props["icon"] == hui.icon.view


@pytest.mark.anyio
async def test_without_write_access_every_row_only_views(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    _scans(store, tmp_path)
    await _open(user, can_admin=False)
    assert _one(user, "volume-open-scans").props["icon"] == hui.icon.view
    await user.should_not_see(marker="volume-add")
    user.find(marker="volume-open-scans").click()
    assert _dialog_open(user)
    await user.should_see("Scanner drive")
    for marker in (
        "volume-dialog-label",
        "volume-dialog-location",
        "volume-dialog-save",
        "volume-dialog-delete",
    ):
        await user.should_not_see(marker=marker)


@pytest.mark.anyio
async def test_the_project_modal_is_read_only_and_shows_the_key(user: User, store: VolumeStore) -> None:
    await _open(user)
    user.find(marker="volume-open-project").click()
    assert _dialog_open(user)
    await user.should_see(PROJECT_KEY)
    await user.should_not_see(marker="volume-dialog-location")
    await user.should_not_see(marker="volume-dialog-save")


@pytest.mark.anyio
async def test_save_updates_label_description_and_location_but_never_the_key(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    _scans(store, tmp_path / "a")
    await _open(user)
    user.find(marker="volume-open-scans").click()
    await user.should_see(SCANS)
    await user.should_not_see(marker="volume-dialog-suggested")  # a user volume has no library
    await user.should_not_see(marker="volume-dialog-reset")
    await _type(user, "volume-dialog-label", "Scans 2")
    await _type(user, "volume-dialog-description", "")
    await _type(user, "volume-dialog-location", str(tmp_path / "b"))
    user.find(marker="volume-dialog-save").click()
    assert _fresh(store) == {SCANS: VolumeEntry(SCANS, "Scans 2", "", tmp_path / "b")}
    assert not _dialog_open(user)
    assert _one(user, "volume-location-scans").props["title"] == str(tmp_path / "b")


@pytest.mark.anyio
async def test_a_store_error_shows_in_the_edit_modal_and_keeps_it_open(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    _scans(store, tmp_path)
    await _open(user)
    user.find(marker="volume-open-scans").click()
    await _type(user, "volume-dialog-location", "rel/dir")
    user.find(marker="volume-dialog-save").click()
    await user.should_see(
        _store_message(
            lambda: store.update(SCANS, label="Scans", description="Scanner drive", location=Path("rel/dir"))
        )
    )
    assert _dialog_open(user)
    assert _fresh(store)[SCANS].location == tmp_path


@pytest.mark.anyio
async def test_delete_drops_the_volume(user: User, store: VolumeStore, tmp_path: Path) -> None:
    _scans(store, tmp_path)
    await _open(user)
    user.find(marker="volume-open-scans").click()
    user.find(marker="volume-dialog-delete").click()
    assert _fresh(store) == {}
    assert not _dialog_open(user)
    await user.should_not_see(marker="volume-row-scans")


@pytest.mark.anyio
async def test_a_library_volume_resets_instead_of_deleting(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    store.ensure(MODELS, label="Models", description="", location=tmp_path / "m")
    store.update(MODELS, location=tmp_path / "elsewhere", label="Mine")
    await _open(user)
    user.find(marker="volume-open-models").click()
    await user.should_see(f"Suggested location: {tmp_path / 'm'}")
    await user.should_not_see(marker="volume-dialog-delete")
    user.find(marker="volume-dialog-reset").click()
    assert _fresh(store) == {MODELS: VolumeEntry(MODELS, "Mine", "", tmp_path / "m", tmp_path / "m")}
    assert not _dialog_open(user)
    assert _one(user, "volume-location-models").props["title"] == str(tmp_path / "m")


@pytest.fixture
def project(tmp_path: Path, test_injector) -> Path:
    """An open project; ``test_injector`` puts the previous one back after the test."""
    root = tmp_path / "project"
    root.mkdir()
    di_context.set_workspace_root(root)
    return root


@pytest.mark.anyio
async def test_the_examples_volume_changes_only_its_location_for_this_project(
    user: User, store: VolumeStore, project: Path, tmp_path: Path
) -> None:
    await _open(user)
    user.find(marker="volume-open-examples").click()
    await user.should_not_see(marker="volume-dialog-label")
    await user.should_not_see(marker="volume-dialog-delete")
    await _type(user, "volume-dialog-location", str(tmp_path / "shared"))
    user.find(marker="volume-dialog-save").click()

    assert volume_location(EXAMPLES_KEY) == tmp_path / "shared"
    assert (project / ".haywire" / "volumes.toml").is_file()
    assert not _dialog_open(user)


@pytest.mark.anyio
async def test_the_examples_reset_goes_back_to_the_projects_folder(
    user: User, store: VolumeStore, project: Path, tmp_path: Path
) -> None:
    store.update(EXAMPLES_KEY, location=tmp_path / "shared")
    await _open(user)
    user.find(marker="volume-open-examples").click()
    user.find(marker="volume-dialog-reset").click()

    assert volume_location(EXAMPLES_KEY) == project / "examples"


@pytest.mark.anyio
async def test_a_library_volume_without_a_suggestion_has_no_reset(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    store.add(MODELS, label="Models", description="", location=tmp_path)
    await _open(user)
    user.find(marker="volume-open-models").click()
    await user.should_not_see(marker="volume-dialog-reset")
    await user.should_not_see(marker="volume-dialog-delete")


@pytest.mark.anyio
async def test_the_add_modal_adds_a_user_volume(user: User, store: VolumeStore, tmp_path: Path) -> None:
    await _open(user)
    user.find(marker="volume-add").click()
    await _type(user, "volume-add-name", "scans")
    await user.should_see(SCANS)
    await _type(user, "volume-add-label", "Scans")
    await _type(user, "volume-add-description", "Scanner drive")
    await _type(user, "volume-add-location", str(tmp_path))
    user.find(marker="volume-add-confirm").click()
    assert _fresh(store) == {SCANS: VolumeEntry(SCANS, "Scans", "Scanner drive", tmp_path)}
    assert not _dialog_open(user)
    await user.should_see(marker="volume-location-scans")


@pytest.mark.anyio
async def test_an_empty_label_in_the_add_modal_falls_back_to_the_name(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    await _open(user)
    user.find(marker="volume-add").click()
    await _type(user, "volume-add-name", "scans")
    await _type(user, "volume-add-location", str(tmp_path))
    user.find(marker="volume-add-confirm").click()
    assert _fresh(store)[SCANS].label == "scans"


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("name", "location"),
    [("Bad Name", "/tmp"), ("scans", "rel/dir")],
)
async def test_invalid_input_in_the_add_modal_shows_the_store_message_and_writes_nothing(
    user: User, store: VolumeStore, name: str, location: str
) -> None:
    await _open(user)
    user.find(marker="volume-add").click()
    await _type(user, "volume-add-name", name)
    await _type(user, "volume-add-location", location)
    user.find(marker="volume-add-confirm").click()
    await user.should_see(
        _store_message(
            lambda: store.add(user_volume_key(name), label=name, description="", location=Path(location))
        )
    )
    assert _dialog_open(user)
    assert _fresh(store) == {}


@pytest.mark.anyio
async def test_adding_an_existing_name_shows_the_error(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    _scans(store, tmp_path)
    await _open(user)
    user.find(marker="volume-add").click()
    await _type(user, "volume-add-name", "scans")
    await _type(user, "volume-add-location", str(tmp_path / "other"))
    user.find(marker="volume-add-confirm").click()
    await user.should_see(
        _store_message(lambda: store.add(SCANS, label="scans", description="", location=tmp_path / "other"))
    )
    assert _fresh(store)[SCANS].location == tmp_path


@pytest.mark.anyio
async def test_malformed_file_shows_the_message_in_the_modal_instead_of_crashing(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    store.path.write_text("[volumes\nbroken")
    await _open(user)
    user.find(marker="volume-add").click()
    await _type(user, "volume-add-name", "scans")
    await _type(user, "volume-add-location", str(tmp_path))
    user.find(marker="volume-add-confirm").click()
    await user.should_see(
        _store_message(lambda: store.add(SCANS, label="scans", description="", location=tmp_path))
    )
    assert _dialog_open(user)
    assert store.path.read_text() == "[volumes\nbroken"


@pytest.mark.anyio
async def test_a_session_demoted_after_draw_gets_the_error_in_the_modal(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    _scans(store, tmp_path)
    contexts: list[MagicMock] = []

    @ui.page("/")
    def page() -> None:
        context = _context()
        contexts.append(context)
        VolumesEditor(MagicMock()).draw(context, ui.column())

    await user.open("/")
    user.find(marker="volume-open-scans").click()
    await _type(user, "volume-dialog-location", "/tmp")
    contexts[0].can_admin.return_value = False
    user.find(marker="volume-dialog-save").click()
    await user.should_see(marker="volume-dialog-error")
    assert _dialog_open(user)
    assert _fresh(store)[SCANS].location == tmp_path


# -- RevealAddVolume: a library asks the user to add a volume

REQUEST = RevealAddVolume(name="agent-claude", volume_label="Agent Claude Code", description="Its folder")


def _request(location: Path) -> RevealAddVolume:
    return RevealAddVolume(
        name=REQUEST.name,
        volume_label=REQUEST.volume_label,
        description=REQUEST.description,
        location=str(location),
    )


def _value(user: User, marker: str) -> str:
    return _one(user, marker).value


def test_the_reveal_hook_keeps_the_request_for_an_admin_session() -> None:
    context = _context()
    assert VolumesEditor._on_reveal_add_volume(context, REQUEST) is True
    assert context.data[VolumesState].pending_add is REQUEST


def test_the_reveal_hook_vetoes_without_admin_and_keeps_nothing() -> None:
    context = _context(can_admin=False)
    assert VolumesEditor._on_reveal_add_volume(context, REQUEST) is False
    assert context.data[VolumesState].pending_add is None


@pytest.mark.anyio
async def test_a_request_opens_the_add_modal_filled_in_and_add_makes_the_user_volume(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    _, context = await _open(user, pending=_request(tmp_path))
    assert _dialog_open(user)
    assert context.data[VolumesState].pending_add is None
    assert _value(user, "volume-add-name") == "agent-claude"
    assert _value(user, "volume-add-label") == "Agent Claude Code"
    assert _value(user, "volume-add-description") == "Its folder"
    assert _value(user, "volume-add-location") == str(tmp_path)
    await user.should_see("Key: user:volume:agent-claude")
    user.find(marker="volume-add-confirm").click()
    key = user_volume_key("agent-claude")
    assert _fresh(store) == {key: VolumeEntry(key, "Agent Claude Code", "Its folder", tmp_path)}


@pytest.mark.anyio
async def test_cancel_on_a_requested_add_writes_nothing(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    await _open(user, pending=_request(tmp_path))
    assert _dialog_open(user)
    await dismiss(user)
    assert not _dialog_open(user)
    assert _fresh(store) == {}
    assert not store.path.exists()


@pytest.mark.anyio
async def test_the_user_may_change_the_requested_name_before_adding(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    await _open(user, pending=_request(tmp_path))
    await _type(user, "volume-add-name", "claude")
    user.find(marker="volume-add-confirm").click()
    assert list(_fresh(store)) == [user_volume_key("claude")]


@pytest.mark.anyio
async def test_a_request_to_an_open_editor_opens_its_add_modal(
    user: User, store: VolumeStore, tmp_path: Path
) -> None:
    editor, context = await _open(user)
    await user.should_not_see(marker="volume-dialog")
    request = _request(tmp_path)
    assert VolumesEditor._on_reveal_add_volume(context, request)
    editor._on_pending_add(context, MagicMock())  # the field signal carries nothing
    assert _dialog_open(user)
    assert _value(user, "volume-add-name") == "agent-claude"
    assert context.data[VolumesState].pending_add is None


@pytest.mark.anyio
async def test_a_request_is_opened_once(user: User, store: VolumeStore, tmp_path: Path) -> None:
    editor, context = await _open(user, pending=_request(tmp_path))
    await dismiss(user)
    # The new tab's own subscriber also receives the signal that created it: nothing is left to open.
    editor._on_pending_add(context, MagicMock())  # the field signal carries nothing
    assert not _dialog_open(user)


# -- VolumesChanged: a write elsewhere redraws the rows


@pytest.mark.anyio
async def test_volumes_changed_redraws_the_rows(user: User, store: VolumeStore, tmp_path: Path) -> None:
    editor, context = await _open(user)
    await user.should_not_see(marker="volume-row-scans")
    # Another session's editor, or a library's ensure_volume, writes the file.
    VolumeStore(store.path).add(SCANS, label="Scans", description="", location=tmp_path)
    editor._on_volumes_changed(context, VolumesChanged())
    await user.should_see(marker="volume-row-scans")


# -- RevealAddVolume through the shell: the hook runs, the slot reveals, the editor opens the modal


class _Registry:
    """The slice of EditorRegistry the shell's reveal and a slot's wrappers touch."""

    _KEY = VolumesEditor.class_identity.registry_key

    def list_names(self) -> list[str]:
        return [self._KEY]

    def get(self, key: str) -> Any:
        return VolumesEditor if key == self._KEY else None

    get_by_key = get

    def get_by_default_slot(self, slot: SlotName) -> dict:
        return {self._KEY: VolumesEditor} if slot is SlotName.ACTION else {}

    def add_batch_event_subscriber(self, _cb: Any) -> None:
        pass

    def remove_batch_event_subscriber(self, _cb: Any) -> None:
        pass

    def add_event_subscriber(self, _key: Any, _cb: Any) -> None:
        pass

    def remove_event_subscriber(self, _key: Any, _cb: Any) -> None:
        pass


def _window(*, visible: bool) -> tuple[SignalPeer, IconSlot, MagicMock]:
    """Build one studio window: a peer, a shell, and the ACTION slot holding the Volumes editor."""
    peer = SignalPeer(SignalDispatcher())
    context = _context()
    context.can_access.return_value = True
    session: Any = MagicMock()
    session.context = context
    session.subscribe = peer.subscribe
    context.data[VolumesState].session = lambda: peer
    registry: Any = _Registry()
    slot = IconSlot(
        session=session, name=SlotName.ACTION, registry=registry, bar_place="left", visible=visible
    )
    slot.populate_from_snapshot({})
    with ui.row() as row:
        slot.render(row)
    shell = AppShell(session=session, editor_registry=registry)
    shell._managed_slots = {SlotName.ACTION: slot}
    shell._subscribe_reveal_on_editors()
    return peer, slot, context


@pytest.mark.anyio
@pytest.mark.parametrize("visible", [False, True])
async def test_a_published_request_reveals_the_editor_with_the_add_modal_filled_in(
    user: User, store: VolumeStore, tmp_path: Path, visible: bool
) -> None:
    windows: list[tuple[SignalPeer, IconSlot, MagicMock]] = []

    @ui.page("/")
    def page() -> None:
        windows.append(_window(visible=visible))

    await user.open("/")
    peer, slot, context = windows[0]
    peer.publish(_request(tmp_path))
    assert slot.visible is True
    assert slot.active_binding_id == VolumesEditor.class_identity.registry_key
    assert _dialog_open(user)
    assert _value(user, "volume-add-name") == "agent-claude"
    assert context.data[VolumesState].pending_add is None
    await dismiss(user)
    assert _fresh(store) == {}

    # Again, now that the tab is drawn: its own subscriber opens the modal.
    peer.publish(_request(tmp_path))
    assert _dialog_open(user)
    user.find(marker="volume-add-confirm").click()
    assert list(_fresh(store)) == [user_volume_key("agent-claude")]
