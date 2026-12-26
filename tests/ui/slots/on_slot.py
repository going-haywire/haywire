"""The studio's slots as a user meets them: the real shell on a page, its editors a library's (CS-V2, V3).

A slot is drawn by the studio's own ``AppShell`` for a real session (``tests/studio/real_shell.py``),
over the session library system's editor registry. Where a slot's behaviour needs an editor the
barn has none of (one that vetoes its close, one whose ``on_focus`` raises), the test writes it as
a library writes one: a module of ``@editor`` classes in the ``editors`` folder of a package under
a temporary folder, scanned into that registry with ``EditorRegistry.add_folder``
(``EditorLibrary``), and taken out again with ``remove_folder``, as a library's disable does.
Each module's source starts with ``EDITOR_PRELUDE``.

A test then acts as the browser does, through ``tests/ui/widget/on_page.py``: a click on a tab or
an icon (``click_tab``), on a tab's close button (``close_button``), on a control an editor drew
(``press``), or a slot's drag-resize (``drag_resize``). It reads back what the page shows: the
tabs of a bar (``tabs_in``), the editor a slot shows (``shown_in``), an editor's marks
(``marks_in``), an element's ``props``, ``classes`` and ``style``.

    library = editor_library({"notes": EDITOR_PRELUDE + '''
        @editor(default_slot=SlotName.EDIT, opens="on_context")
        class Notes(BaseEditor):
            def draw(self, context, container):
                with container:
                    mark("notes")
    '''})
"""

from __future__ import annotations

import json
import sys
import textwrap
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from nicegui import ui
from nicegui.testing import User

from haywire.core.library.identity import LibraryIdentity
from haywire.ui.editor.identity import SlotName
from tests.studio.real_shell import binding, shown_in, shown_panel, tabs_in
from tests.ui.widget.on_page import click, send

__all__ = [
    "EDITOR_PRELUDE",
    "EditorLibrary",
    "aside_toggle",
    "bar_of",
    "sized_box",
    "binding",
    "click_tab",
    "close_button",
    "drag_resize",
    "drop_editor_library",
    "editor_library_in",
    "has_dirty_marker",
    "layout_file",
    "marks_in",
    "panel_of",
    "press",
    "save_layout",
    "saved_layout",
    "shown_in",
    "shown_panel",
    "slot_element",
    "tab_of",
    "tabs_in",
    "write_editor_library",
    "write_layout",
]

_SLOT_TAB = "slot-tab:"  # the test id a slot gives each tab of its bar (``Slot._stamp_bar_item``)


# =============================================================================
# A library of editors, scanned from its folder
# =============================================================================

EDITOR_PRELUDE = """\
from nicegui import ui

from haywire.api.workbench import AccessTier, BaseEditor, OpenBehavior, SlotName, editor
from tests.ui.slots.on_slot import mark
"""

_LIBRARY_INIT = '''\
"""A library of the test's own: its ``Library`` names the library each of its editors belongs to."""

from haywire.core.library.identity import LibraryIdentity


class Library:
    class_identity = LibraryIdentity(
        name={name!r}, label={name!r}, folder_path={folder!r}, module_name={name!r}
    )
'''


def mark(name: str) -> ui.label:
    """Draw an element naming what an editor drew, for ``marks_in`` to read."""
    return ui.label(name).props(f"data-mark={name}")


@dataclass
class EditorLibrary:
    """A library's editors in the session's ``EditorRegistry``, scanned from its ``editors`` folder."""

    registry: Any  # haywire.ui.editor.registry.EditorRegistry
    identity: LibraryIdentity
    folder: Path  # the ``editors`` folder
    root: Path  # the folder on ``sys.path`` the package sits in
    dropped: bool = False  # taken out of the registry already (``drop_editor_library``)

    def module(self, name: str) -> Any:
        """The imported module of the folder's file ``<name>.py``."""
        return sys.modules[f"{self.identity.module_name}.editors.{name}"]

    def editor(self, module: str, name: str) -> Any:
        """The registered editor class ``name`` of the folder's module ``module``."""
        cls = getattr(self.module(module), name)
        assert self.registry.get(cls.class_identity.registry_key) is cls, f"{name} is not registered"
        return cls


def write_editor_library(root: Path, registry: Any, modules: dict[str, str]) -> EditorLibrary:
    """Write ``modules`` (file stem to source) as a library's ``editors`` folder under ``root``; scan it.

    The package has a name of its own, so its editors' registry keys and modules never meet
    another test's. A registry batch reaches the slots of a shell already open, as a library
    installed while the studio runs does.
    """
    package = f"haybale_slottest_{uuid.uuid4().hex[:12]}"
    package_dir = root / package
    folder = package_dir / "editors"
    folder.mkdir(parents=True)
    (package_dir / "__init__.py").write_text(_LIBRARY_INIT.format(name=package, folder=str(package_dir)))
    (folder / "__init__.py").write_text("")
    for stem, source in modules.items():
        (folder / f"{stem}.py").write_text(textwrap.dedent(source))
    sys.path.insert(0, str(root))
    identity = LibraryIdentity(
        name=package, label=package, folder_path=str(package_dir), module_name=package
    )
    registry.add_folder(str(folder), identity)
    return EditorLibrary(registry=registry, identity=identity, folder=folder, root=root)


@contextmanager
def editor_library_in(library_system: Any, root: Path, modules: dict[str, str]) -> Iterator[EditorLibrary]:
    """Scan ``modules`` into the editor registry of ``library_system`` for the block; dropped after it."""
    from haywire.ui.editor.registry import EditorRegistry

    library = write_editor_library(root, library_system.injector.get(EditorRegistry), modules)
    try:
        yield library
    finally:
        drop_editor_library(library)


def drop_editor_library(library: EditorLibrary) -> None:
    """Take the library's editors out of the registry, as its disable does, and forget its modules.

    The registry tells the slots of a shell still open, which close the editors' tabs. A library
    dropped already is left alone.
    """
    if library.dropped:
        return
    library.dropped = True
    library.registry.remove_folder(str(library.folder), library.identity)
    prefix = library.identity.module_name
    # A copy first: a thread of the page (a reload's worker) may import while this runs.
    for name in [m for m in list(sys.modules) if m == prefix or m.startswith(prefix + ".")]:
        del sys.modules[name]
    if str(library.root) in sys.path:
        sys.path.remove(str(library.root))


# =============================================================================
# What the page shows
# =============================================================================


def slot_element(user: User, slot: SlotName) -> ui.element:
    """The element the shell draws ``slot`` in, marked ``data-hw-slot``: bar and area together."""
    assert user.client is not None
    (element,) = [el for el in user.client.elements.values() if el.props.get("data-hw-slot") == slot.value]
    return element


def tab_of(user: User, slot: SlotName, tab: str) -> ui.tab:
    """The tab (or rail icon) of ``slot``'s bar for the :func:`binding` ``tab``."""
    (element,) = [
        el
        for el in slot_element(user, slot).descendants()
        if isinstance(el, ui.tab) and el.props.get("data-testid") == f"{_SLOT_TAB}{tab}"
    ]
    return element


def bar_of(user: User, slot: SlotName) -> ui.tabs:
    """The ``ui.tabs`` of ``slot``'s bar: the one that holds the slot's tabs."""
    (bar,) = [
        el
        for el in slot_element(user, slot).descendants()
        if isinstance(el, ui.tabs)
        and any(str(t.props.get("data-testid", "")).startswith(_SLOT_TAB) for t in el.descendants())
    ]
    return bar


def click_tab(user: User, slot: SlotName, tab: str) -> None:
    """Click the tab (or rail icon) ``tab`` of ``slot``'s bar, as the browser reports it.

    Quasar's ``QTab`` updates its bar first, which sends ``update:modelValue`` when the bar's
    value changes, and emits its own ``click`` after (``QTab``'s ``onClick``); the browser sends
    both, in that order. A tab the first event's handler already replaced takes no event, as the
    server drops an event for an element that is gone.
    """
    element = tab_of(user, slot, tab)
    bar = bar_of(user, slot)
    assert user.client is not None
    value = bar.value
    if (value.props.get("name") if isinstance(value, ui.tab) else value) != tab:
        send(user, bar, "update:modelValue", tab)
    if element.id in user.client.elements:
        send(user, element, "click", {})


def close_button(user: User, slot: SlotName, tab: str) -> ui.button | None:
    """The close button the slot draws on the tab ``tab``, or ``None`` when it draws none."""
    buttons = [
        el
        for el in tab_of(user, slot, tab).descendants()
        if isinstance(el, ui.button) and "hw-tab-close" in el.classes
    ]
    assert len(buttons) <= 1
    return buttons[0] if buttons else None


def has_dirty_marker(user: User, slot: SlotName, tab: str) -> bool:
    """Whether the slot draws its unsaved-work marker on the tab ``tab``."""
    return any("hw-tab-dirty" in el.classes for el in tab_of(user, slot, tab).descendants())


def panel_of(user: User, slot: SlotName, tab: str) -> ui.element:
    """The tab panel ``slot`` draws the editor of the tab ``tab`` in (``data-hw-binding``)."""
    (panel,) = [
        el
        for el in slot_element(user, slot).descendants()
        if isinstance(el, ui.tab_panel) and el.props.get("data-hw-binding") == tab
    ]
    return panel


def marks_in(element: ui.element) -> list[str]:
    """The ``data-mark`` names drawn inside ``element``, in page order."""
    return [str(el.props["data-mark"]) for el in element.descendants() if "data-mark" in el.props]


def aside_toggle(user: User) -> ui.button:
    """The top bar's ASIDE toggle (its icon is ``hui.icon.aside``), drawn again as the slot changes."""
    assert user.client is not None
    (toggle,) = [
        el
        for el in user.client.elements.values()
        if isinstance(el, ui.button) and el.props.get("icon") == "view_sidebar"
    ]
    return toggle


def sized_box(user: User, slot: SlotName) -> ui.element:
    """The box of ``slot`` the drag-resize script finds by its id, ``hw-slot-<slot>``, and sizes."""
    assert user.client is not None
    (box,) = [el for el in user.client.elements.values() if el.props.get("id") == f"hw-slot-{slot.value}"]
    return box


def press(user: User, element: ui.element, action: str) -> None:
    """Click the control marked ``data-action=<action>`` that an editor drew inside ``element``."""
    (control,) = [el for el in element.descendants() if el.props.get("data-action") == action]
    click(user, control)


def drag_resize(user: User, slot: SlotName, size: int) -> None:
    """Drag ``slot``'s divider to ``size`` pixels: the shell's drag script reports the size on release.

    The script emits ``hw-slot-resize`` with the slot's name and its new size, a page-wide event
    (``emitEvent``), which NiceGUI delivers to the page's layout.
    """
    assert user.client is not None
    send(user, user.client.layout, "hw-slot-resize", {"slot": slot.value, "size": size})


# =============================================================================
# The workspace layout file
# =============================================================================


def save_layout(studio: Any, shell: Any) -> None:
    """Save the workspace layout of ``shell``'s page, as the top bar's *Save workspace layout* does.

    The button has the studio's app save it (``real_editor._Project.save_workspace``, which runs
    ``HaywireApp.save_workspace``): the shell's ``collect_snapshot`` merged into the layout last
    saved, written through the project's ``WorkspaceManager``. The button's own gate, edit access,
    is the shell folder's (``tests/ui/shell/test_app_shell.py``).
    """
    studio.session.app_state.save_workspace(shell=shell)


def layout_file(root: Path) -> Path:
    """The workspace layout file of the project at ``root``: ``.haywire/workspace_state.json``."""
    return root / ".haywire" / "workspace_state.json"


def saved_layout(root: Path) -> dict[str, Any]:
    """The workspace layout saved for the project at ``root``, as the file holds it."""
    return json.loads(layout_file(root).read_text())


def write_layout(root: Path, layout: dict[str, Any]) -> None:
    """Write ``layout`` as the project's saved workspace layout, as an earlier save left it."""
    path = layout_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(layout))
