"""Update Macro…: a modified instance goes back to its macro, carrying its changes.

The card is swapped for a placement at once, as one undoable step. The macro's own document
opens in a macro tab holding the instance's contents, unsaved; the user's Save writes the file,
and the reload brings every placement up to date.

The macro ``Blur`` is a real file, registered under ``haybale-TEST_A``, a library the test
library system holds as an editable install, so its macros may be edited in place. The verb is
clicked in the selection menu of a real graph editor (``tests/graph_editor/real_editor.py``),
whose haystack is the session's own; the user's Save is ``GraphEntry.save``, and the file
watcher's event after it is delivered as the watcher delivers it.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.core.graph.types import ChangeReason
from haywire.core.signals import Reveal
from tests.access_stubs import TierStub
from tests.core.test_macro.test_macro_reload import _ADD, _modified
from tests.core.test_macro.test_macro_reload import _document as _reload_document
from tests.graph_editor.real_editor import OpenGraph, open_graph_editor
from tests.graph_editor.test_group_verbs import _macro_submenu, _tooltip_of
from tests.graph_editor.test_layout_submenu import _click, _menu
from tests.graph_editor.test_selection_toolbar_provider import _icon_of, _is_row
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_CARD = "haywire-core:node:GraphNode"
_PRINT = "haybale-testing:node:PrintProbeNode"
_EDITABLE = "haybale-TEST_A"  # an editable install in the test library system
_NOT_INSTALLED = "testlib"  # a library no environment holds


# ---------------------------------------------------------------------------
# The macro
# ---------------------------------------------------------------------------


def _document(graph: Any, interface_ports: tuple[str, ...] = ("gain",)) -> dict[str, Any]:
    """A macro document over ``interface_ports``, in the format a studio save writes."""
    document = _reload_document(graph, interface_ports=interface_ports)
    # The reload tests' flat ``meta`` is one the registry reads but a graph cannot load.
    document.pop("meta", None)
    return document


def _unloadable(document: dict[str, Any]) -> dict[str, Any]:
    """``document`` with a variable table no graph can load: its one variable has no name."""
    return {**document, "variables": {"broken": {}}}


@dataclass
class Macro:
    """A registered macro file: its path, registry key, and the registry that holds it."""

    path: Path
    key: str
    identity: Any
    registry: Any

    def saved(self) -> None:
        """Deliver the file watcher's event for a save of the macro's file."""
        _modified(self.registry, self.path, self.identity)


@contextmanager
def _registered(
    folder: Path, library: str, document: dict[str, Any], library_system: Any
) -> Iterator[Macro]:
    """``Blur``, written into ``folder`` and registered as a macro of ``library``; removed after."""
    from haywire.core.library.identity import LibraryIdentity

    folder.mkdir()
    path = folder / "Blur.hwm"
    path.write_text(json.dumps(document))
    identity = LibraryIdentity(label=library, name=library, folder_path=str(folder), module_name=library)
    registry = library_system.get_macro_registry()
    registry.add_folder(str(folder), identity)
    try:
        yield Macro(path=path, key=f"{library}:macro:Blur", identity=identity, registry=registry)
    finally:
        registry.remove_folder(str(folder), identity)


@pytest.fixture
def blur(tmp_path, library_system, graph_with_library_system) -> Iterator[Macro]:
    """``Blur``, one interface port, in a library whose macros may be edited in place."""
    with _registered(
        tmp_path / "macros", _EDITABLE, _document(graph_with_library_system), library_system
    ) as macro:
        yield macro


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.EDIT)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


# ---------------------------------------------------------------------------
# Opening a macro holding a document (HaystackState.open_macro_with)
# ---------------------------------------------------------------------------


def _input_ports(graph: Any) -> set[str]:
    (boundary,) = [w for w in graph.node_wrappers.values() if w.registry_key.endswith("SubgraphInputNode")]
    return set(boundary.node.ports)


def test_a_macro_opened_with_a_document_holds_it_unsaved(haystack, blur, graph_with_library_system):
    from haybale_haystack.graph_entry import EntryKind

    document = _document(graph_with_library_system, interface_ports=("gain", "radius"))
    on_disk = blur.path.read_text()

    entry = haystack.open_macro_with(blur.path, document)

    assert entry.kind is EntryKind.MACRO
    assert entry.unsaved is True
    assert entry.path == blur.path
    assert haystack.get_by_path(blur.path) is entry
    assert "radius" in _input_ports(entry.graph)
    assert blur.path.read_text() == on_disk, "nothing is written until the user saves"


def test_a_document_replaces_a_clean_open_macro_and_its_tab_hears_of_it(
    haystack, heard, blur, graph_with_library_system
):
    """The open tab shows the new contents: its canvas learns of them through the graph's validation."""
    entry = haystack.open_macro(blur.path)
    entry.editor.create_wrapper(_PRINT, position=(100.0, 100.0))
    entry.graph.force_validation()
    assert entry.save() is None
    added: set[str] = set()
    entry.graph.subscribe_to_validation(
        lambda result: added.update(
            n for n, reason in result.nodes.items() if reason == ChangeReason.NODE_ADDED
        )
    )
    document = _document(graph_with_library_system, interface_ports=("gain", "radius"))
    heard.clear()

    reopened = haystack.open_macro_with(blur.path, document)

    assert reopened is entry
    assert entry.unsaved is True
    assert entry.editor.can_undo() is False, "the history described contents that are gone"
    assert set(entry.graph.node_wrappers) == set(document["nodes"])
    assert set(document["nodes"]) <= added
    assert {"GraphUnsavedChanged", "GraphDataMutated"} <= set(heard.kinds())


def test_a_document_is_refused_over_unsaved_edits(haystack, blur, graph_with_library_system):
    entry = haystack.open_macro(blur.path)
    entry.editor.create_wrapper(_PRINT, position=(100.0, 100.0))
    assert entry.unsaved is True
    before = set(entry.graph.node_wrappers)

    with pytest.raises(ValueError, match="Blur"):
        haystack.open_macro_with(blur.path, _document(graph_with_library_system))

    assert set(entry.graph.node_wrappers) == before


def test_a_document_that_fails_to_load_leaves_the_open_macro_as_its_file_has_it(
    haystack, blur, graph_with_library_system
):
    entry = haystack.open_macro(blur.path)
    entry.graph.force_validation()
    on_disk = set(entry.graph.node_wrappers)

    with pytest.raises(ValueError, match="Blur"):
        haystack.open_macro_with(
            blur.path, _unloadable(_document(graph_with_library_system, ("gain", "radius")))
        )

    assert entry.unsaved is False
    assert set(entry.graph.node_wrappers) == on_disk


def test_a_document_that_fails_to_load_discards_the_open_macros_history(
    haystack, blur, graph_with_library_system
):
    """The history described the contents the failed load replaced; a node it deleted is released."""
    entry = haystack.open_macro(blur.path)
    deleted = entry.editor.create_wrapper(_PRINT, position=(100.0, 100.0))
    entry.graph.force_validation()
    assert entry.editor.remove_elements([deleted.node_id], [])
    assert entry.save() is None

    with pytest.raises(ValueError, match="Blur"):
        haystack.open_macro_with(blur.path, _unloadable(_document(graph_with_library_system)))

    assert entry.editor.can_undo() is False
    assert deleted.is_cleaned_up is True


def test_a_failed_load_whose_file_is_gone_closes_the_open_macro(haystack, blur, graph_with_library_system):
    """With neither the document nor the file loadable, no empty clean entry is left behind."""
    haystack.open_macro(blur.path)
    blur.path.unlink()

    with pytest.raises(ValueError, match="Blur"):
        haystack.open_macro_with(blur.path, _unloadable(_document(graph_with_library_system)))

    assert haystack.get_by_path(blur.path) is None


def test_a_document_that_fails_to_load_opens_no_macro(haystack, blur, graph_with_library_system):
    with pytest.raises(ValueError, match="Blur"):
        haystack.open_macro_with(blur.path, _unloadable(_document(graph_with_library_system)))

    assert haystack.get_by_path(blur.path) is None


def test_a_save_of_a_macro_opened_with_a_document_writes_it_to_the_macros_file(
    haystack, blur, graph_with_library_system
):
    entry = haystack.open_macro_with(blur.path, _document(graph_with_library_system, ("gain", "radius")))

    assert entry.save() is None

    assert entry.unsaved is False
    assert "radius" in blur.path.read_text()


def test_a_macro_opened_with_a_document_is_not_saved_elsewhere(
    haystack, blur, graph_with_library_system, tmp_path
):
    """A macro's file name is its registry key: a copy elsewhere would be a second macro, made silently."""
    entry = haystack.open_macro_with(blur.path, _document(graph_with_library_system, ("gain", "radius")))
    elsewhere = tmp_path / "Sharpen.hwm"

    assert haystack.save_graph(entry, save_as=elsewhere) is False

    assert not elsewhere.exists()
    assert entry.unsaved is True
    assert haystack.get_by_path(blur.path) is entry


async def test_a_document_replacing_an_open_macro_leaves_no_batch_to_announce_later(
    studio_user, haystack, heard, blur, graph_with_library_system
):
    """The load's validation is flushed before the call returns; a later flush has nothing to announce."""
    entry = haystack.open_macro(blur.path)
    entry.graph.force_validation()
    haystack.open_macro_with(blur.path, _document(graph_with_library_system, ("gain", "radius")))
    heard.clear()

    entry.graph.force_validation()

    assert heard.kinds() == []


# ---------------------------------------------------------------------------
# The verb, clicked in the selection menu
# ---------------------------------------------------------------------------


def _instance_of(macro: Macro, *, grow_pin: bool = False, record: dict[str, str]) -> Any:
    """A ``prepare`` that detaches the graph's placement of ``macro`` and changes the instance.

    Adds a Print node inside it, and with ``grow_pin`` an interface port ``radius`` wired from
    a host node. ``record`` receives the card's id (``"card"``) and the added node's (``"added"``).
    """

    def prepare(entry: Any) -> None:
        from haywire.barn.builtin.types import FLOAT

        graph, editor = entry.graph, entry.editor
        (placement,) = [w.node_id for w in graph.node_wrappers.values() if w.registry_key == macro.key]
        graph.force_validation()
        card_id, refusal = editor.detach_placement_from_macro(placement, _CARD)
        assert card_id is not None, refusal
        card = graph.get_node_wrapper(card_id)
        interior = card.node.resolve_definition()
        added = interior.create_node_wrapper(_PRINT, position=(100.0, 100.0))
        interior.force_validation()
        if grow_pin:
            boundary_in = interior.input_node.node
            with boundary_in.rejig(include=[]):
                boundary_in.add(FLOAT.as_outlet("radius", label="Radius"))
            interior.force_validation()
            graph.force_validation()
            assert "in_radius" in card.node.ports
            producer = editor.create_wrapper(_ADD, position=(-300.0, 0.0))
            assert editor.create_edge(producer.node_id, "result", card_id, "in_radius")
        graph.force_validation()
        editor.history_manager.clear()
        record.update(card=card_id, added=added.node_id)

    return prepare


async def _host(
    user: Any, studio: Any, macro: Macro, *, grow_pin: bool = False
) -> tuple[OpenGraph, dict[str, str]]:
    """An editor over a graph holding a modified instance of ``macro``; ids of its card and added node."""
    ids: dict[str, str] = {}
    opened = await open_graph_editor(
        user, studio, nodes=[macro.key], prepare=_instance_of(macro, grow_pin=grow_pin, record=ids)
    )
    opened.entry.graph.force_validation()
    return opened, ids


def _update_row(menu: Any) -> Any:
    """The Update Macro… row of the Macro submenu, greyed or not.

    Panels draw in their order: Update Macro (30) comes before Revert and Forget (40).
    """
    submenu = _macro_submenu(menu)
    assert submenu is not None
    rows = [el for el in submenu.descendants() if _is_row(el) and _icon_of(el) is not None]
    return rows[0]


def _greyed(row: Any) -> bool:
    return "hw-disabled" in row.classes


def _placements(graph: Any, macro: Macro) -> list[Any]:
    from haywire.core.macro.source import is_macro_placement

    return [
        w for w in graph.node_wrappers.values() if w.registry_key == macro.key and is_macro_placement(w.node)
    ]


def _prints(card: Any) -> int:
    """Print nodes in a placement's interior; a placement re-keys the template's node ids."""
    interior = card.node.resolve_definition()
    return sum(1 for w in interior.node_wrappers.values() if w.registry_key == _PRINT)


def _haystack(opened: OpenGraph) -> Any:
    return opened.entry.haystack


async def _update(user: Any, opened: OpenGraph, ids: dict[str, str]) -> None:
    """Right-click the instance and click Update Macro…."""
    _click(user, _update_row(await _menu(user, ids["card"])))


async def test_update_swaps_the_card_and_opens_the_macro_with_the_instances_contents(
    studio_user, studio, blur
):
    from haybale_graph_editor.editors.graph_editor import GraphEditor

    opened, ids = await _host(studio_user, studio, blur)
    revealed: list[Reveal] = []
    opened.session.subscribe(Reveal, revealed.append)

    await _update(studio_user, opened, ids)

    assert await eventually(lambda: _haystack(opened).get_by_path(blur.path) is not None)
    assert opened.entry.graph.get_node_wrapper(ids["card"]) is None
    assert len(_placements(opened.entry.graph, blur)) == 1
    assert opened.entry.editor.can_undo() is True, "the swap is one undoable step"
    macro = _haystack(opened).get_by_path(blur.path)
    assert macro.unsaved is True
    assert ids["added"] in macro.graph.node_wrappers
    (reveal,) = revealed
    assert (reveal.editor, reveal.binding_id) == (GraphEditor, macro.binding_id)
    (notice,) = studio_user.notify.messages
    assert "Blur" in notice
    assert "1" in notice  # one placement, in one open graph


async def test_one_undo_brings_the_instance_back(studio_user, studio, blur):
    opened, ids = await _host(studio_user, studio, blur)
    await _update(studio_user, opened, ids)
    assert await eventually(lambda: opened.entry.graph.get_node_wrapper(ids["card"]) is None)

    assert opened.entry.editor.undo()

    assert opened.entry.graph.get_node_wrapper(ids["card"]) is not None
    assert _placements(opened.entry.graph, blur) == []


async def test_update_warns_when_the_macro_changed_since_the_instance_was_made(
    studio_user, studio, blur, graph_with_library_system
):
    """Saving the instance's contents would replace the macro's newer changes: the user is told."""
    opened, ids = await _host(studio_user, studio, blur)
    blur.path.write_text(
        json.dumps(_document(graph_with_library_system, interface_ports=("gain", "radius")))
    )
    blur.saved()

    await _update(studio_user, opened, ids)

    assert await eventually(lambda: len(studio_user.notify.messages) == 2)
    assert all("Blur" in message for message in studio_user.notify.messages)


async def test_update_is_refused_when_admin_is_lost_while_the_menu_is_open(studio_user, studio, blur, tier):
    """Update Macro… writes into a library: the click checks the tier again, and nothing changes."""
    opened, ids = await _host(studio_user, studio, blur)
    row = _update_row(await _menu(studio_user, ids["card"]))
    tier(AccessTier.EDIT)

    _click(studio_user, row)

    assert await eventually(lambda: len(studio_user.notify.messages) == 1)
    assert opened.entry.graph.get_node_wrapper(ids["card"]) is not None
    assert _haystack(opened).get_by_path(blur.path) is None


async def test_update_is_refused_when_the_macro_tab_was_edited_while_the_menu_was_open(
    studio_user, studio, blur
):
    """The row can be stale: the click checks again, and neither the card nor the tab changes."""
    opened, ids = await _host(studio_user, studio, blur)
    row = _update_row(await _menu(studio_user, ids["card"]))
    tab = _haystack(opened).open_macro(blur.path)
    tab.editor.create_wrapper(_PRINT, position=(100.0, 100.0))
    assert await eventually(lambda: tab.unsaved), "the edit's validation pass has run"
    before = set(tab.graph.node_wrappers)

    _click(studio_user, row)

    assert await eventually(lambda: len(studio_user.notify.messages) == 1)
    assert "Blur" in studio_user.notify.messages[0]
    assert opened.entry.graph.get_node_wrapper(ids["card"]) is not None
    assert set(tab.graph.node_wrappers) == before


async def test_saving_the_opened_macro_updates_every_placement(studio_user, studio, blur):
    opened, ids = await _host(studio_user, studio, blur)
    other = _haystack(opened).create_new()
    sibling = other.editor.create_wrapper(blur.key, position=(0.0, 0.0))
    other.graph.force_validation()
    assert _prints(sibling) == 0

    await _update(studio_user, opened, ids)
    assert await eventually(lambda: _haystack(opened).get_by_path(blur.path) is not None)
    (placement,) = _placements(opened.entry.graph, blur)
    assert _prints(placement) == 0, "before the save, the placement is the macro as it stands"
    assert _haystack(opened).get_by_path(blur.path).save() is None
    blur.saved()

    assert _prints(sibling) == 1, "the instance's added node reached the other graph"
    assert _prints(placement) == 1


async def test_a_pin_the_instance_added_and_wired_is_connected_after_the_save(studio_user, studio, blur):
    """The swap comes before the save, so the edge waits on a pin the reload brings."""
    opened, ids = await _host(studio_user, studio, blur, grow_pin=True)
    other = _haystack(opened).create_new()
    sibling = other.editor.create_wrapper(blur.key, position=(0.0, 0.0))
    other.graph.force_validation()
    host = opened.entry.graph

    await _update(studio_user, opened, ids)
    assert await eventually(lambda: _haystack(opened).get_by_path(blur.path) is not None)
    host.force_validation()
    (before,) = host.edge_wrappers.values()
    assert before.state.error_formal is not None, "the placement lacks the pin until the save"
    assert _haystack(opened).get_by_path(blur.path).save() is None
    blur.saved()
    host.force_validation()

    (placement,) = _placements(host, blur)
    assert "in_radius" in placement.node.ports
    assert "in_radius" in sibling.node.ports
    (edge,) = [e for e in host.edge_wrappers.values() if e.sink_node_id == placement.node_id]
    assert edge.inlet_port_id == "in_radius"
    assert not edge.state.error_formal
    assert edge.is_valid()


async def test_what_the_save_writes_is_a_macro_the_registry_reads(studio_user, studio, blur):
    opened, ids = await _host(studio_user, studio, blur)
    await _update(studio_user, opened, ids)
    assert await eventually(lambda: _haystack(opened).get_by_path(blur.path) is not None)

    _haystack(opened).get_by_path(blur.path).save()
    blur.saved()

    json.loads(blur.path.read_text())
    assert blur.registry.get_lastevent(blur.key).error is None


# ---------------------------------------------------------------------------
# The row
# ---------------------------------------------------------------------------


async def test_the_row_is_offered_on_a_modified_instance_and_not_on_a_placement(studio_user, studio, blur):
    """The menu asks the panel's poll with the session's selection, as the right-click left it."""
    from haybale_haystack.panels.graph.menu.macro import UpdateMacroMenuPanel

    opened, ids = await _host(studio_user, studio, blur)
    placement = opened.entry.editor.create_wrapper(blur.key, position=(0.0, 400.0))
    opened.entry.graph.force_validation()

    on_instance = await _menu(studio_user, ids["card"])
    assert UpdateMacroMenuPanel.poll(opened.session.context) is True
    assert not _greyed(_update_row(on_instance))

    await _menu(studio_user, placement.node_id)
    assert UpdateMacroMenuPanel.poll(opened.session.context) is False


async def test_the_row_is_greyed_while_the_macro_tab_has_unsaved_edits(studio_user, studio, blur):
    opened, ids = await _host(studio_user, studio, blur)
    tab = _haystack(opened).open_macro(blur.path)
    tab.editor.create_wrapper(_PRINT, position=(100.0, 100.0))
    assert await eventually(lambda: tab.unsaved), "the edit's validation pass has run"

    menu = await _menu(studio_user, ids["card"])

    row = _update_row(menu)
    assert _greyed(row)
    assert "Blur" in _tooltip_of(menu, row)


async def test_the_row_is_greyed_with_the_reason_a_library_cannot_be_edited_in_place(
    studio_user, studio, library_system, graph_with_library_system, tmp_path
):
    from haywire.core.macro.source import macro_edit_refusal

    with _registered(
        tmp_path / "elsewhere", _NOT_INSTALLED, _document(graph_with_library_system), library_system
    ) as macro:
        opened, ids = await _host(studio_user, studio, macro)

        menu = await _menu(studio_user, ids["card"])

        row = _update_row(menu)
        assert _greyed(row)
        assert _tooltip_of(menu, row) == macro_edit_refusal(macro.key, library_system)


async def test_the_row_is_greyed_when_the_macro_is_gone(studio_user, studio, blur):
    opened, ids = await _host(studio_user, studio, blur)
    blur.registry.remove_folder(str(blur.path.parent), blur.identity)
    try:
        menu = await _menu(studio_user, ids["card"])

        row = _update_row(menu)
        assert _greyed(row)
        assert "Blur" in _tooltip_of(menu, row)
    finally:
        blur.registry.add_folder(str(blur.path.parent), blur.identity)
