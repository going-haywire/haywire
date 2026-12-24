"""A settings form drawn on a page under NiceGUI's user simulation, and what a user does to it (CS-V2, V3).

The form is drawn by ``render_settings``, ``render_schema`` or ``render_keys`` inside a real page,
for a real session's context, as a panel of the Properties editor draws it. A test then acts as
the browser does: it clicks a row menu's entry, or delivers a widget's event, through NiceGUI's
own event handling (``tests/ui/widget/on_page.py``), and checks what the page shows and the value
the bag or the registry holds. The browser is the one thing outside the process.

A row is found by the ``data-field`` its renderer stamps for browser tests, and a row menu's
entries by their place in the menu (``RowMenu``), never by their wording (CS-V6).

    async def test_x(user, ctx):
        form = await draw_form(user, lambda: render_settings(ctx, bag, route=None))
        click(user, row_menu(form.row("gain")).reset)
        assert bag.gain == 1.0
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from nicegui import ui
from nicegui.element import Element
from nicegui.elements.mixins.disableable_element import DisableableElement
from nicegui.testing import User

from haywire.ui.elements.flyout import FlyoutMenu
from tests.ui.widget.on_page import click, shown


@dataclass
class Form:
    """A form drawn on the user's page: the element it is drawn in, and how to draw it again."""

    user: User
    box: ui.element
    draw: Callable[[], object]

    def row(self, name: str) -> ui.element:
        """The row of field ``name`` (its ``data-field``)."""
        (found,) = [el for el in self.box.descendants() if el.props.get("data-field") == name]
        return found

    def has_row(self, name: str) -> bool:
        """Whether the form drew a row for field ``name``."""
        return any(el.props.get("data-field") == name for el in self.box.descendants())

    def group(self, category: str) -> ui.element:
        """The section the form draws category ``category``'s rows in (``data-category-group``)."""
        (found,) = [el for el in self.box.descendants() if el.props.get("data-category-group") == category]
        return found

    def layout(self) -> list[tuple[str, str]]:
        """The form's sections and rows in page order: ``("group", category)`` or ``("field", name)``."""
        out: list[tuple[str, str]] = []
        for el in self.box.descendants():
            if (category := el.props.get("data-category-group")) is not None:
                out.append(("group", category))
            elif name := el.props.get("data-field"):
                out.append(("field", name))
        return out

    def errors(self) -> list[str]:
        """The text of each error the form shows for a refused value (``data-error``)."""
        return [
            el.text
            for el in self.box.descendants()
            if isinstance(el, ui.label) and el.props.get("data-error") == "true" and shown(el)
        ]

    def redraw(self) -> None:
        """Draw the form again in the same element, as a panel redraws: the old one is deleted first."""
        with self.user.client:  # type: ignore[union-attr]
            self.box.clear()
            with self.box:
                self.draw()

    def remove(self) -> None:
        """Delete the form from the page, as a panel that no longer applies is cleared."""
        with self.user.client:  # type: ignore[union-attr]
            self.box.clear()


async def draw_form(user: User, draw: Callable[[], object]) -> Form:
    """Open a page on which ``draw`` draws a form; return it.

    ``draw`` runs inside the page, so a form drawn there is the user's; ``Form.redraw`` runs it again.
    """
    boxes: list[ui.element] = []

    @ui.page("/")
    def page() -> None:
        with ui.column() as box:
            draw()
        boxes.append(box)

    await user.open("/")
    (box,) = boxes
    return Form(user=user, box=box, draw=draw)


async def draw_forms(user: User, *draws: Callable[[], object]) -> list[Form]:
    """Open a page on which each of ``draws`` draws a form of its own, side by side; return them in order."""
    boxes: list[ui.element] = []

    @ui.page("/")
    def page() -> None:
        for draw in draws:
            with ui.column() as box:
                draw()
            boxes.append(box)

    await user.open("/")
    return [Form(user=user, box=box, draw=draw) for box, draw in zip(boxes, draws, strict=True)]


# =============================================================================
# A row
# =============================================================================


def _menu_of(row: ui.element) -> ui.context_menu:
    (menu,) = [el for el in row.descendants() if isinstance(el, ui.context_menu)]
    return menu


def _outside_menu(row: ui.element) -> list[Element]:
    """The elements of ``row`` but those of its menu, which the browser shows only on a right-click."""
    in_menu = {id(el) for el in _menu_of(row).descendants()} if _has_menu(row) else set()
    return [el for el in row.descendants() if id(el) not in in_menu]


def _has_menu(row: ui.element) -> bool:
    return any(isinstance(el, ui.context_menu) for el in row.descendants())


def label_of(row: ui.element) -> str:
    """The text the row's label shows: the field's label and its marks (``•`` set, ``→`` promoted)."""
    shown_cells = {id(el) for el in _outside_menu(row)}
    (cell,) = [el for el in row.descendants() if "sf-label" in el.classes]
    # A registry row's menu sits in its label cell, its captions labels too; the browser shows
    # them only on a right-click.
    (label,) = [el for el in cell.descendants() if isinstance(el, ui.label) and id(el) in shown_cells]
    return label.text


def widget_cells(row: ui.element) -> list[ui.element]:
    """The cells of the row's value column (``sf-widget``), whatever they hold."""
    return [el for el in _outside_menu(row) if "sf-widget" in el.classes]


def _blocked(element: Any, top: Any) -> bool:
    """Whether a pointer can't reach ``element``: it, or one above it up to ``top``, ignores the pointer."""
    current = element
    while current is not None:
        if current.style.get("pointer-events") == "none":
            return True
        if current is top:
            return False
        current = current.parent_slot.parent if current.parent_slot is not None else None
    return False


def takes_input(row: ui.element) -> bool:
    """Whether the row's widget takes the user's input: it is shown, and the browser lets the user edit it.

    A widget takes no input when Quasar disables its root (``:disable``) or when its root sits
    under ``pointer-events: none``, the design guide's disabled style (§2.11). A row that shows
    only a read-only label (the fallback, or "promoted") takes none.
    """
    for cell in widget_cells(row):
        if not shown(cell) or isinstance(cell, ui.label) or not cell.default_slot.children:
            continue
        root = cell.default_slot.children[0]  # the widget's root: it renders inside its cell
        if isinstance(root, DisableableElement) and not root.enabled:
            continue
        if not _blocked(root, row):
            return True
    return False


def ui_state(row: ui.element) -> str:
    """The ``UiState`` the row is drawn in, as its ``data-ui-state`` names it (``normal``, ``disabled``)."""
    return str(row.props["data-ui-state"])


# =============================================================================
# A row's menu
# =============================================================================


@dataclass
class RowMenu:
    """A row's right-click menu, its entries by their place in it.

    The order is the one ``_build_row_menu`` and ``_render_field_row`` draw: the promotion entry
    (Demote, or a "Promote to" flyout of directions), Reset, which every row lists, Set to none for
    a field that may hold none, and the Develop flyout last.
    """

    reset: ui.menu_item
    promote: dict[str, ui.menu_item] = field(default_factory=dict)  # direction name -> its entry
    promote_anchor: ui.element | None = None  # the element that opens the directions
    demote: ui.menu_item | None = None
    none: ui.menu_item | None = None
    develop: ui.menu_item | None = None  # the flyout anchor

    def entries(self) -> list[str]:
        """The names of the entries the menu offers, in order; a direction as ``promote:<name>``."""
        names = [f"promote:{d}" for d in self.promote]
        names += [n for n in ("demote", "reset", "none", "develop") if getattr(self, n) is not None]
        return names


def choose(user: User, entry: ui.menu_item | None) -> None:
    """Click a menu ``entry`` as the user does; the menu must offer it."""
    assert entry is not None, "the menu offers no such entry"
    click(user, entry)


def _caption(item: ui.menu_item) -> str:
    """A menu item's caption: the text of its first section or label child."""
    for child in item.default_slot.children:
        text = getattr(child, "text", None)
        if text:
            return str(text)
    return ""


def _flyout_of(item: Element) -> FlyoutMenu | None:
    return next((c for c in item.default_slot.children if isinstance(c, FlyoutMenu)), None)


def row_menu(row: ui.element) -> RowMenu:
    """Read ``row``'s right-click menu (``RowMenu``)."""
    promote: dict[str, ui.menu_item] = {}
    promote_anchor: ui.element | None = None
    develop: ui.menu_item | None = None
    plain: list[ui.menu_item] = []
    for child in _menu_of(row).default_slot.children:
        if isinstance(child, ui.menu_item):
            if _flyout_of(child) is not None:
                develop = child
            else:
                plain.append(child)
            continue
        anchors = [el for el in child.descendants() if isinstance(el, ui.menu_item) and _flyout_of(el)]
        if not anchors:
            continue  # a tooltip of an entry
        # The "Promote to" flyout sits in a wrapper that carries its access stamp.
        (anchor,) = anchors
        promote_anchor = child
        flyout = _flyout_of(anchor)
        assert flyout is not None
        # A direction's entry is named by its PortType, a name with a function (CS-V6).
        promote = {_caption(item): item for item in flyout.descendants() if isinstance(item, ui.menu_item)}
    demote = plain.pop(0) if row.props.get("data-promoted") == "true" and plain else None
    assert plain, "the row menu lists no Reset"
    reset = plain.pop(0)
    none = plain.pop(0) if plain else None
    assert not plain, "the row menu holds an entry the reader does not know"
    return RowMenu(
        reset=reset,
        promote=promote,
        promote_anchor=promote_anchor,
        demote=demote,
        none=none,
        develop=develop,
    )


@dataclass
class DevelopEntry:
    """One entry of the Develop flyout: the code it opens, and its two places to open it."""

    anchor: ui.menu_item
    in_context: ui.menu_item  # "Open in Context": the component's source in the context slot
    in_code_editor: ui.menu_item  # "Open in Code Editor": its file in the edit slot


def develop_entries(menu: RowMenu) -> list[DevelopEntry]:
    """The entries of ``menu``'s Develop flyout, in order: the settings source, then the panel source."""
    assert menu.develop is not None, "the row menu offers no Develop flyout"
    flyout = _flyout_of(menu.develop)
    assert flyout is not None
    entries = []
    for anchor in flyout.default_slot.children:
        if not isinstance(anchor, ui.menu_item):
            continue
        body = _flyout_of(anchor)
        assert body is not None
        in_context, in_code_editor = [
            el for el in body.default_slot.children if isinstance(el, ui.menu_item)
        ]
        entries.append(DevelopEntry(anchor=anchor, in_context=in_context, in_code_editor=in_code_editor))
    return entries


def enabled(item: Any) -> bool:
    """Whether a menu entry takes a click: neither Quasar-disabled nor under ``pointer-events: none``."""
    return bool(item.enabled) and item.style.get("pointer-events") != "none"
