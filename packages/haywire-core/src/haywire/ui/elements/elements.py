"""haywire.ui.elements — Haywire Design System component wrappers.

Thin wrappers around NiceGUI / Quasar elements, pre-configured with the
Haywire visual language: correct CSS token usage, spacing, typography, and
interaction patterns.

Import as:

    from haywire.ui import elements as hui

    # or if you prefer the short alias:
    from haywire.ui.elements import panel_header, list_item, empty_state

Every function returns the outermost NiceGUI element so callers can still
chain .classes(), .style(), .props(), .on() for one-off overrides.  The goal
is to encode the 90% case — not to prevent customisation.
"""

from __future__ import annotations

import inspect as _inspect
import json as _json
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from contextvars import ContextVar
from typing import TYPE_CHECKING, Any

from nicegui import ui
from nicegui.elements.mixins.text_element import TextElement as _TextElement

from haywire.core.signals.keys import format_combo as _format_combo
from haywire.ui.elements.icons import AppIcon

if TYPE_CHECKING:
    from haywire.core.signals import EditorCommand

# ──────────────────────────────────────────────────────────────────────────────
# Colour & style constants (internal)
# ──────────────────────────────────────────────────────────────────────────────

_BORDER = "border-bottom: 1px solid var(--hw-border);"
_BORDER_RIGHT = "border-right: 1px solid var(--hw-border);"
_BORDER_LEFT = "border-left: 1px solid var(--hw-border);"
_BORDER_TOP = "border-top: 1px solid var(--hw-border);"
_BG_SURFACE = "background: var(--hw-bg-surface);"
_BG_PAGE = "background: var(--hw-bg-page);"
_BG_ELEVATED = "background: var(--hw-bg-elevated);"

_TRANSITION_BG = "transition: background-color 0.15s ease, color 0.15s ease;"

# Hover style for list items — CSS defined in shell.py _static_css.
_LIST_HOVER_CLASS = "hw-list-item-hover"


# ──────────────────────────────────────────────────────────────────────────────
# 8.1  Panel Header
# ──────────────────────────────────────────────────────────────────────────────


@contextmanager
def panel_header(title: str, *, icon: str | None = None, is_dirty: bool = False):
    """A slim bar at the top of a panel with title, optional icon, and space for action buttons.

    Use as a context manager — place action buttons inside.

    Anatomy::

        ┌─[icon 16px]─[title text-sm font-medium]────────────[action buttons]─┐
        │                         border-b                                      │

    Visual rules:
    - Padding: ``px-2 py-1.5``
    - Background: inherited from parent (transparent)
    - Bottom border: ``1px solid var(--hw-border)``
    - ``flex-shrink-0`` to prevent compression
    - Icon: 16px, ``hw-text-dim``
    - Title: ``text-sm font-medium hw-text-body truncate flex-1``
    - Actions: ``hui.icon_action()`` buttons floated right

    Usage::

        with hui.panel_header("Files", icon="folder") as header:
            hui.icon_action("refresh", tooltip="Refresh", on_click=self._refresh)

    Yields the ui.row container so callers can further customise if needed.
    """
    row = ui.row().classes("w-full items-center px-2 py-1.5 flex-shrink-0 gap-1").style(_BORDER)
    with row:
        _header_title(title, icon=icon, is_dirty=is_dirty)
        yield row


def _header_title(title: str | None, *, icon: str | None, is_dirty: bool) -> None:
    """Draw a header's icon, dirty dot and title label into the current row; each only when given."""
    if icon:
        ui.icon(icon, size="16px").classes("hw-text-dim")
    if is_dirty:
        ui.element("div").classes("w-2 h-2 rounded-full flex-shrink-0 bg-amber-400").style(
            "border: 1px solid var(--hw-border);"
        )
    if title is not None:
        ui.label(title).classes("text-sm font-medium hw-text-body truncate flex-1")


@contextmanager
def slot_header(title: str | None = None, *, icon: str | None = None, is_dirty: bool = False):
    """The slot bar of an editor in an ACTION or CONTEXT slot. Use as a context manager.

    The same height, background and separator as the tab bar of the EDIT and
    INFO slots, and lit with it when its slot is the active slot. The row holds
    ``panel_header``'s icon, dirty dot and title, then the action buttons placed
    inside the ``with`` block; without ``title`` it holds only the icon and dirty dot
    asked for, and the caller fills the rest.

    Example::

        with hui.slot_header("Files", icon="folder"):
            hui.icon_action("refresh", tooltip="Refresh", on_click=self._refresh)

        with hui.slot_header():
            hui.fitted_path(path).classes("hw-hint font-mono flex-1")
    """
    row = (
        ui.row()
        .classes("w-full items-center px-2 flex-shrink-0 gap-1 hw-slot-header")
        .style(f"min-height: 36px; {_BG_SURFACE} {_BORDER}")
    )
    with row:
        _header_title(title, icon=icon, is_dirty=is_dirty)
        yield row


@contextmanager
def editor_toolbar():
    """A toolbar row an editor draws below its slot's tab bar. Use as a context manager.

    Never lit with the active slot: only the slot bar above it is.

    Example::

        with hui.editor_toolbar():
            ui.label(str(path)).classes("text-xs hw-text-muted truncate flex-1")
            hui.icon_action("save", tooltip="Save", on_click=save, command=Save)
    """
    row = (
        ui.row()
        .classes("w-full items-center px-3 flex-shrink-0 gap-2 hw-editor-toolbar")
        .style(f"min-height: 32px; {_BG_SURFACE} {_BORDER}")
    )
    with row:
        yield row


# ──────────────────────────────────────────────────────────────────────────────
# 8.2  Info Bar
# ──────────────────────────────────────────────────────────────────────────────


def info_bar(
    label: str,
    *,
    badge: str | None = None,
    badge_color: str = "blue-grey",
    suffix: str | None = None,
) -> ui.row:
    """A contextual metadata bar (e.g. showing the open file name + language + size).

    Visual rules:
    - Height: ``min-height: 28px``
    - Padding: ``px-3 py-1``
    - Background: ``var(--hw-bg-surface)``
    - Bottom border: ``1px solid var(--hw-border)``
    - ``flex-shrink-0``
    - Label: ``text-xs font-medium hw-text-body``
    - Badge (optional): Quasar badge with ``color=blue-grey rounded outline text-xs``
    - Suffix (optional): ``text-xs hw-text-dim ml-auto``

    Usage::

        hui.info_bar("main.py", badge="python", suffix="12,480 B")
    """
    row = (
        ui.row()
        .classes("w-full items-center gap-2 px-3 py-1 flex-shrink-0")
        .style(f"{_BG_SURFACE} {_BORDER} min-height: 28px;")
    )
    with row:
        ui.label(label).classes("text-xs font-medium hw-text-body")
        if badge:
            ui.badge(badge).props(f"color={badge_color} rounded outline").classes("text-xs")
        if suffix:
            ui.label(suffix).classes("text-xs hw-text-dim ml-auto")
    return row


# ──────────────────────────────────────────────────────────────────────────────
# 8.3  Empty State
# ──────────────────────────────────────────────────────────────────────────────


def empty_state(
    message: str,
    *,
    icon: str = "folder_open",
    hint: str | None = None,
    icon_size: str = "40px",
) -> ui.column:
    """Centered placeholder for panels with no content.

    Visual rules:
    - Centred vertically and horizontally
    - Vertical padding: ``60–80px`` top (pushes content into upper-centre)
    - Icon: ``36–48px``, ``hw-text-dim``
    - Primary message: ``text-sm hw-text-muted``
    - Hint (optional): ``text-xs hw-text-dim``
    - Gap between icon and text: ``gap-3``

    Usage::

        hui.empty_state("Select a file from the Files panel", icon="folder_open")
        hui.empty_state("No results", icon="search", hint="Try a different query")
    """
    col = ui.column().classes("w-full h-full items-center justify-center gap-3").style("padding: 72px 0;")
    with col:
        ui.icon(icon, size=icon_size).classes("hw-text-dim")
        ui.label(message).classes("text-sm hw-text-muted")
        if hint:
            ui.label(hint).classes("text-xs hw-text-dim")
    return col


# ──────────────────────────────────────────────────────────────────────────────
# 8.4  List Item
# ──────────────────────────────────────────────────────────────────────────────


def list_item(
    label: str,
    *,
    sublabel: str | None = None,
    caption: str | None = None,
    dot_color: str | None = None,
    on_click: Callable | None = None,
    active: bool = False,
) -> ui.row:
    """An interactive row for browsers and selection lists.

    Visual rules:
    - Padding: ``px-2 py-1.5``
    - Full width, ``rounded`` (4px)
    - Hover: ``var(--hw-bg-hover)`` background — never ``bg-white/10``
    - Cursor: ``pointer``
    - Gap: ``gap-2``
    - Status dot (optional): ``w-2 h-2 rounded-full``, Quasar named colour
    - Label: ``text-sm font-medium truncate``
    - Sublabel: ``text-xs hw-text-dim``
    - Caption (optional third line, such as where a listed thing is): ``text-xs hw-text-muted``
    - Parent text column: ``flex-1 gap-0 min-w-0``
    - Active (the selected row): ``.hw-list-item--active``, an accent bar on the left edge,
      an accent-tinted background and the label in ``var(--hw-accent)``; no hover background

    Usage::

        hui.list_item("Visiongraph", sublabel="v0.0.1", dot_color="green",
                       on_click=lambda: select(lib))
        hui.list_item("Project", active=True)   # the row the list has selected
    """
    hover = "" if active else _LIST_HOVER_CLASS
    active_class = "hw-list-item--active" if active else ""
    row = ui.row().classes(
        f"w-full px-2 py-1.5 cursor-pointer {hover} {active_class} items-center gap-2 rounded"
    )
    if on_click:
        row.on("click", lambda _e=None, fn=on_click: fn())
    with row:
        if dot_color:
            ui.element("div").classes(f"w-2 h-2 rounded-full bg-{dot_color}-500 flex-shrink-0")
        with ui.column().classes("flex-1 gap-0 min-w-0"):
            ui.label(label).classes("hw-list-item-label text-sm font-medium truncate")
            if sublabel:
                ui.label(sublabel).classes("text-xs hw-text-dim")
            if caption:
                ui.label(caption).classes("text-xs hw-text-muted")
    return row


# ──────────────────────────────────────────────────────────────────────────────
# 8.5  Section Label
# ──────────────────────────────────────────────────────────────────────────────


def label(text: str) -> ui.label:
    """A body-tier text label.

    Visual rules:
    - Text: ``text-sm hw-text-body``

    Usage::

        hui.label("No settings available.")
    """
    return ui.label(text).classes("text-sm hw-text-body truncate")


def heading(text: str) -> ui.label:
    """A screen heading: the one title line of a step, dialog or page section (§3.6).

    Visual rules: ``.hw-heading`` — ``text-sm font-medium hw-text-body``.

    Usage::

        hui.heading("Save changes before closing?")
    """
    return ui.label(text).classes("hw-heading")


def section_label(text: str) -> ui.label:
    """An uppercase tracking label that separates groups within a list or panel.

    Visual rules:
    - ``.hw-section-label``: ``text-xs`` bold, tracking, uppercase, ``hw-text-dim``
    - Padding: ``0.5rem var(--hw-inset) 0.25rem`` — the inset is ``px-2`` in a
      panel list, and 0 in a popup body, a dialog card or a ``hui.box``, so the
      label lines up with the content below it
    - These labels are structural markers, not content — they should be the
      dimmest text in the panel.

    Usage::

        hui.section_label("Required")
    """
    return ui.label(text).classes("hw-section-label truncate")


def subject(text: str, *, mono: bool = False, tone: str | None = None) -> ui.label:
    """The name a row or a box is about, above or beside its detail (§3.6).

    Visual rules: ``.hw-subject`` — ``text-xs font-medium hw-text-body``.

    Args:
        mono: Add ``font-mono``, for identifiers.
        tone: A colour token such as ``"--hw-positive"`` that replaces the body colour.

    Usage::

        hui.subject("numpy-tools")
        hui.subject("haybale_core", mono=True)
        hui.subject("+ numpy-tools", mono=True, tone="--hw-positive")
    """
    lbl = ui.label(text).classes("hw-subject font-mono" if mono else "hw-subject")
    if tone:
        lbl.style(f"color: var({tone}) !important;")
    return lbl


def hint(text: str) -> ui.label:
    """A line of explanation, status or metadata under a heading or a control (§3.6).

    Visual rules: ``.hw-hint`` — ``text-xs hw-text-muted``. Chain
    ``.classes()`` for ``font-mono``, ``truncate`` or ``whitespace-pre-line``.

    Usage::

        hui.hint("Nothing is written until you apply.")
        hui.hint(path).classes("font-mono truncate")
    """
    return ui.label(text).classes("hw-hint")


def filter_chip(text: str, *, selected: bool = False, on_change: Callable | None = None) -> ui.chip:
    """A value a list can be filtered by: quiet at rest, accent while selected.

    Visual rules: ``.hw-filter-chip``.

    Args:
        text: The value.
        selected: Whether it starts selected.
        on_change: Called with a value-change event when a click selects or deselects it.

    Usage::

        hui.filter_chip("anime", selected=True, on_change=lambda e: narrow(e.value))
    """
    return (
        ui.chip(text, color=None, selectable=True, selected=selected, on_selection_change=on_change)
        .props("dense")
        .classes("hw-filter-chip")
    )


def indented(*, gap: str = "gap-0.5") -> ui.column:
    """A column one indent step (``--hw-indent-step``, 12px) in from its label (§4.6).

    Use it for the items listed under a hint or a section label. Nest it once
    per level for a tree.

    Usage::

        hui.hint("These sources will be contacted:")
        with hui.indented():
            ui.label(url).classes("text-xs font-mono")
    """
    return ui.column().classes(f"hw-indented {gap}")


def box(*, gap: str = "gap-2") -> ui.column:
    """A bordered group inside a popup or panel (§4.6).

    Sets ``--hw-inset`` to 0, so a ``hui.section_label`` inside lines up with
    the rest of the box's content.

    Visual rules: ``.hw-box`` — ``1px solid var(--hw-border)``, 4px radius,
    ``p-2``, ``var(--hw-bg-surface)``.

    Usage::

        with hui.box():
            hui.section_label("Version")
            hui.hint("Every library publishes at the same version.")
    """
    return ui.column().classes(f"hw-box w-full {gap}")


# ──────────────────────────────────────────────────────────────────────────────
# 8.6  Info Row
# ──────────────────────────────────────────────────────────────────────────────


def info_row(
    label: str,
    value: str,
    *,
    copy_value: str | None = None,
    label_width: str = "w-16",
    copyable: bool = True,
) -> ui.row:
    """A key-value metadata row with optional copy-to-clipboard button.

    Visual rules:
    - Row: ``w-full items-center gap-1 py-0.5``
    - Copy button (if ``copy_value`` provided): ``hui.icon_action("content_copy")``
    - ``copyable=False`` drops the copy button (for values nobody copies)
    - Label: ``text-xs hw-text-dim``, fixed width ``w-16 flex-shrink-0``
    - Value: ``text-xs font-mono truncate flex-1 hw-text-body``
    - Long values (>40 chars) get a full-value tooltip automatically

    Tip: for very long values, pass the short display string as ``value`` and
    the full string as ``copy_value``::

        short = (full_key[:48] + "…") if len(full_key) > 50 else full_key
        hui.info_row("Key", short, copy_value=full_key)

    Usage::

        hui.info_row("Key", "haybale-visiongraph:node:WebcamFrame", copy_value=full_key)
    """
    effective_copy = copy_value if copy_value is not None else value
    row = ui.row().classes("w-full items-center gap-1 py-0.5 min-w-0")
    with row:
        if copyable:
            _copy_button(effective_copy)
        ui.label(label).classes(f"text-xs hw-text-dim {label_width} flex-shrink-0")
        lbl = ui.label(value).classes("text-xs font-mono truncate flex-1 hw-text-body")
        # Add tooltip with full value if it's likely truncated
        if len(value) > 40:
            lbl.tooltip(effective_copy)
    return row


# ──────────────────────────────────────────────────────────────────────────────
# 8.7  Code Snippet
# ──────────────────────────────────────────────────────────────────────────────


def code_snippet(
    code: str,
    *,
    label: str | None = None,
    copyable: bool = True,
) -> ui.column:
    """A read-only code snippet with optional label and copy button.

    Visual rules:
    - Outer column: ``w-full gap-0.5 py-1``
    - Label (optional): ``text-xs hw-text-dim``
    - Code container: ``var(--hw-bg-surface)`` background, ``rounded`` (4px),
      ``px-2 py-1``, ``1px solid var(--hw-border)``
    - Code text: ``text-xs font-mono hw-text-body``
    - Copy button inline (``copyable=True`` by default)

    Usage::

        hui.code_block("from my_lib import MyNode", label="Import")
    """
    col = ui.column().classes("w-full gap-0.5 py-1")
    with col:
        if label:
            ui.label(label).classes("text-xs hw-text-dim")
        with ui.row().classes("w-full items-center gap-1 overflow-hidden"):
            if copyable:
                _copy_button(code)
            with (
                ui.element("div")
                .classes("min-w-0 rounded px-2 py-1 overflow-hidden")
                .style(f"{_BG_SURFACE} border: 1px solid var(--hw-border);")
            ):
                ui.label(code).classes("text-xs font-mono hw-text-body")
    return col


# ──────────────────────────────────────────────────────────────────────────────
# 8.8a  Button (labelled action)
# ──────────────────────────────────────────────────────────────────────────────


def button(
    label: str,
    *,
    icon: str | None = None,
    tooltip: str | None = None,
    on_click: Callable | None = None,
    disabled: bool = False,
) -> ui.button:
    """A flat labelled action button for use inside panels.

    Use it when you need a visible text label, optionally with a leading icon;
    ``hui.icon_action`` is the icon-only form and ``hui.dialog_actions`` the
    confirm/cancel pair. Never draw one on a menu surface — that is
    ``hui.menu_row``. Colour is inherited, so never pass Quasar's ``color=``.

    The ``flex`` class is load-bearing: a ``QBtn`` is ``inline-flex``, so
    inside a shrink-to-fit container percentage widths drop out of intrinsic
    sizing and the container's max-content becomes the sum of every button on
    one line, stretching a flyout to the viewport edge. ``display: flex``
    makes each button block-level, and the button itself looks identical.

    Usage::

        hui.button("Delete Node", icon="delete", on_click=self._delete)
        hui.button("Refresh", icon="refresh", on_click=self._refresh)
    """
    btn = ui.button(label, icon=icon).props("flat dense align=left no-wrap").classes("text-sm w-full flex")
    if disabled:
        btn.style("opacity: 0.5; pointer-events: none;")
    if tooltip:
        btn.tooltip(tooltip)
    if on_click and not disabled:
        btn.on("click", lambda fn=on_click: fn())
    return btn


# ──────────────────────────────────────────────────────────────────────────────
# 8.8b  Menu Row (a command in a menu)
# ──────────────────────────────────────────────────────────────────────────────

MENU_ROW_CLASS = "hw-menu-row"
"""Marker class carrying the whole menu-row look. See ``menu_row``."""

MENU_ROW_ICON_CLASS = "hw-menu-row-icon"
"""Marker class for a menu row's icons — coloured by ``--hw-menu-row-icon``."""

#: Pointer events stay on so a ``tooltip=`` still opens on a disabled row; the
#: hover rule in ``app/shell.py`` skips ``.hw-disabled`` itself. ``cursor`` is
#: reset because ``.hw-menu-row`` sets ``pointer``. ``flyout._DISABLED_STYLE``
#: differs: its ``pointer-events: none`` is what keeps an empty submenu shut.
_MENU_ROW_DISABLED_STYLE = "opacity: 0.4; cursor: default"

# Dismisses the whole menu a row is drawn in, from its root down. Set by the
# menu's root (``open_flyout_group(dismiss=...)``, ``hui.flyout``, a command
# ``hui.dropdown``), cleared by a body that does not close, and read by a control at
# construction, so it closes the menu it was drawn in.
_menu_dismiss: ContextVar[Callable[[], None] | None] = ContextVar("_menu_dismiss", default=None)


def menu_dismiss() -> Callable[[], None]:
    """Return a function that closes the menu being drawn, from its root down.

    For a control in a menu that is not a ``hui.menu_row``, or that decides
    for itself when to close. Call it while drawing; the function it returns
    can then be called from any click handler. Outside a menu it does nothing.

    Example::

        def draw(self, ctx, layout):
            dismiss = hui.menu_dismiss()

            def _on_node_selected(info):
                self.actions.create_node_at_click(info.identity.registry_key)
                dismiss()
    """
    dismiss = _menu_dismiss.get()
    return dismiss if dismiss is not None else lambda: None


def _with_dismiss(on_click: Callable, closes: bool) -> Callable[..., Any]:
    """Wrap a click handler so it closes the ambient menu after ``on_click``, when ``closes``.

    A coroutine ``on_click`` returns is returned for NiceGUI to await, and the menu closes after it.
    """
    dismiss = _menu_dismiss.get() if closes else None

    def _run(_e: object = None) -> Any:
        # The command runs first: closing a menu can clear the gesture state
        # (click position, active node) the command still reads.
        result = on_click()
        if _inspect.isawaitable(result):
            # Returned, not scheduled: NiceGUI awaits it under the handler's slot.
            return _await_then(result, dismiss)
        if dismiss is not None:
            dismiss()
        return None

    return _run


async def _await_then(awaitable: Awaitable[Any], dismiss: Callable[[], None] | None) -> None:
    await awaitable
    if dismiss is not None:
        dismiss()


_KEY_HINT_CLASSES = "text-xs hw-text-dim ml-auto font-mono"


def key_hint(command: type[EditorCommand]) -> ui.element | None:
    """Draw ``command``'s first default shortcut as a right-aligned suffix.

    Both spellings are drawn, ``⌘C`` in a ``.hw-keys-mac`` span and ``Ctrl+C``
    in a ``.hw-keys-other`` span; the shell CSS hides the one that does not
    match the ``data-hw-platform`` flag the keymap listener sets on ``<html>``.
    The hint shows the command's class default, whatever an editor's keymap binds.

    Returns:
        A ``display: contents`` wrapper holding the two spans, or ``None`` (and
        nothing drawn) when the command has no default keys.

    Example::

        with ui.row().classes("items-center w-full"):
            ui.label("Copy")
            hui.key_hint(Copy)  # ⌘C on macOS, Ctrl+C elsewhere
    """
    if not command.default_keys:
        return None
    return combo_hint(command.default_keys[0])


def combo_hint(combo: str) -> ui.element:
    """Draw one key combo as a right-aligned suffix, in both platform spellings.

    Draws the same spans as ``key_hint``, for a combo given directly.

    Args:
        combo: A combo in ``EditorCommand.default_keys`` syntax, such as
            ``"Mod+Shift+Z"`` or ``"Backspace"``.

    Returns:
        A ``display: contents`` wrapper holding the two spans.

    Example::

        with ui.row().classes("items-center w-full"):
            ui.label("Delete")
            with ui.element("div").classes("ml-auto flex gap-2"):
                hui.combo_hint("Delete")
                hui.combo_hint("Backspace")
    """
    # ``contents`` lets the spans take part in the parent's flex row, so ``ml-auto`` right-aligns them.
    with ui.element("span").classes("contents") as wrapper:
        _TextElement(tag="span", text=_format_combo(combo, mac=True)).classes(
            f"hw-keys-mac {_KEY_HINT_CLASSES}"
        )
        _TextElement(tag="span", text=_format_combo(combo, mac=False)).classes(
            f"hw-keys-other {_KEY_HINT_CLASSES}"
        )
    return wrapper


def menu_row(
    label: str,
    *,
    icon: str | None = None,
    on_click: Callable | None = None,
    enabled: bool = True,
    tooltip: str | None = None,
    command: type[EditorCommand] | None = None,
    closes: bool = True,
) -> ui.row:
    """One command in a menu — the leaf counterpart of ``hui.submenu_row``.

    Use this, never ``hui.button``, for anything drawn on a menu surface: a
    ``QBtn`` carries Quasar styling no ``--hw-*`` token reaches, so a menu
    built from buttons cannot be themed and will not match the submenu rows
    beside it.

    The look comes entirely from the ``.hw-menu-row`` block in ``app/shell.py``,
    keyed on the marker class this returns rather than on an ancestor, so a row
    reads the same in a popup and in a flyout that portals to ``<body>``. Every
    value there reads a ``--hw-menu-row-*`` token a ``WorkbenchTheme`` can
    restyle.

    ``enabled=False`` greys the row rather than removing it, and keeps pointer
    events, so pass ``tooltip`` to say why the command does not apply.

    ``command`` names the keyboard command the row performs; its shortcut is
    drawn at the right edge (see ``key_hint``), on a disabled row too.

    After ``on_click`` runs, the whole menu the row was drawn in closes, from
    its root down. Pass ``closes=False`` for a command whose result the menu
    shows, such as a toggle that relabels its own row. A row drawn outside any
    menu, inside a body that does not close (a default ``hui.dropdown``,
    ``hui.submenu_row(closes=False)``), or without ``on_click`` closes nothing.

    Usage::

        hui.menu_row("Delete Node", icon=hui.icon.delete, on_click=self._delete)
        hui.menu_row("Delete", icon=hui.icon.delete, enabled=False)
        hui.menu_row(
            "Detach", icon=hui.icon.delete, enabled=False,
            tooltip="Only a promoted pin can be detached",
        )
        # Shows ⌘C / Ctrl+C at the right edge.
        hui.menu_row("Copy", icon=hui.icon.copy, on_click=self._copy, command=Copy)
        # Stays open: the row relabels itself to show the new state.
        hui.menu_row("Fold", icon=hui.icon.node_collapse, on_click=self._toggle, closes=False)
    """
    row = ui.row().classes(f"{MENU_ROW_CLASS} items-center gap-2 w-full")
    with row:
        if icon:
            ui.icon(icon).classes(MENU_ROW_ICON_CLASS)
        ui.label(label).classes("grow")
        if command is not None:
            key_hint(command)
    if tooltip:
        row.tooltip(tooltip)
    if not enabled:
        row.classes(add="hw-disabled").style(_MENU_ROW_DISABLED_STYLE)
    elif on_click:
        row.on("click", _with_dismiss(on_click, closes))
    return row


# ──────────────────────────────────────────────────────────────────────────────
# 8.8  Icon Action
# ──────────────────────────────────────────────────────────────────────────────


def icon_action(
    icon: str,
    *,
    tooltip: str | None = None,
    on_click: Callable | None = None,
    size: str = "xs",
    command: type[EditorCommand] | None = None,
    closes: bool = True,
    stop: bool = False,
) -> ui.button:
    """A minimal icon-only button for inline actions (refresh, close, copy).

    Visual rules:
    - Props: ``flat round dense size={size}``
    - Colour: inherited (theme-aware); no Quasar ``color=`` prop
    - Disabled: use ``opacity: 0.4; pointer-events: none`` — never a grey fill
    - Tooltip applied if provided

    ``command`` names the keyboard command the button performs; its first
    default shortcut is appended to ``tooltip`` as ``"Copy (Ctrl+C)"``. A
    tooltip is plain text, so it always shows the non-macOS spelling.

    In a menu, the button is a command like ``hui.menu_row``: after
    ``on_click`` runs, the menu closes. ``closes=False`` keeps it open. In an
    editor, a toolbar or a content dropdown there is no menu to close.

    ``stop=True`` binds ``click.stop``: the press does not reach the elements
    around the button, so a button on a clickable row (``hui.list_item``) runs
    its action without also selecting the row.

    Standard icon vocabulary: ``refresh``, ``close``, ``content_copy``,
    ``add``, ``delete``, ``edit``, ``expand_more``, ``expand_less``.

    Usage::

        hui.icon_action("refresh", tooltip="Refresh tree", on_click=refresh)
        hui.icon_action(hui.icon.copy, tooltip="Copy", on_click=copy, command=Copy)
        # In a context menu's icon row, a toggle that keeps the menu up.
        hui.icon_action(hui.icon.locked, tooltip="Lock", on_click=toggle_lock, closes=False)
        # On a clickable row, an action that does not select the row.
        hui.icon_action(hui.icon.pause, tooltip="Disable", on_click=disable, stop=True)
    """
    btn = ui.button(icon=icon).props(f"flat round dense size={size}")
    if tooltip and command is not None and command.default_keys:
        tooltip = f"{tooltip} ({_format_combo(command.default_keys[0], mac=False)})"
    if tooltip:
        btn.tooltip(tooltip)
    if on_click:
        btn.on("click.stop" if stop else "click", _with_dismiss(on_click, closes))
    return btn


# ──────────────────────────────────────────────────────────────────────────────
# 8.9  Toolbar Button
# ──────────────────────────────────────────────────────────────────────────────


def toolbar_button(
    icon: str,
    *,
    is_active: bool = False,
    tooltip: str | None = None,
    on_click: Callable | None = None,
) -> ui.button:
    """An icon button for the activity bar or context bar.

    Visual rules:
    - Size: ``w-10 h-10`` (40×40px)
    - Border-radius: ``10px`` (``lg`` tier) — do not flatten to 0 or round to full
    - Classes: ``hw-shell-toolbar-btn``, plus ``hw-shell-toolbar-btn-active`` when active
    - Props: ``flat round``
    - States: rest → muted icon, hover → elevated bg + body colour,
      active → elevated bg + accent colour + inset ring
    - Transition: ``background-color 0.15s ease, color 0.15s ease``

    Usage::

        hui.toolbar_button("folder", is_active=True, tooltip="Files", on_click=switch)
    """
    classes = "hw-shell-toolbar-btn w-10 h-10"
    if is_active:
        classes += " hw-shell-toolbar-btn-active"
    btn = ui.button(icon=icon).classes(classes).props("flat round")
    if tooltip:
        btn.tooltip(tooltip)
    if on_click:
        btn.on("click", lambda _e=None, fn=on_click: fn())
    return btn


# ──────────────────────────────────────────────────────────────────────────────
# 8.10  Surface Button
# ──────────────────────────────────────────────────────────────────────────────


def surface_button(
    icon: str,
    *,
    is_active: bool = False,
    available: bool = True,
    tooltip: str | None = None,
    on_click: Callable | None = None,
) -> ui.button:
    """A square button for the properties editor's SurfaceToolbar.

    Visual rules:
    - Size: ``36×36px``
    - Border-radius: ``0`` — tiles vertically; any radius creates visual gaps
    - Active: ``var(--hw-accent)`` background, ``#ffffff`` text
    - Unavailable (``available=False``): ``opacity: 0.3; pointer-events: none``
    - Transition: ``background 0.15s``

    Usage::

        hui.surface_button("settings", is_active=True, tooltip="Node Properties")
        hui.surface_button("tune", available=False, tooltip="Not available")
    """
    style = (
        "width: 36px; height: 36px; min-height: 36px; padding: 0;"
        "border-radius: 0; border: none; background: transparent;"
        "transition: background 0.15s;"
    )
    if is_active:
        style += "background: var(--hw-accent) !important;color: #ffffff !important;"
    if not available:
        style += "opacity: 0.3; pointer-events: none;"

    btn = ui.button(icon=icon).props("flat").style(style)
    if tooltip:
        btn.tooltip(tooltip)
    if on_click and available:
        btn.on("click", lambda _e=None, fn=on_click: fn())
    return btn


# ──────────────────────────────────────────────────────────────────────────────
# 8.11  Expansion Section
# ──────────────────────────────────────────────────────────────────────────────


@contextmanager
def expansion_section(
    label: str,
    *,
    icon: str | None = None,
    default_open: bool = True,
    state: dict[str, bool] | None = None,
    panel_key: str | None = None,
):
    """A collapsible section for grouped content in property panels.

    If ``state`` and ``panel_key`` are provided, the expansion state is
    persisted in the caller-owned ``state`` dict across rebuilds. The
    caller is responsible for the dict's lifetime — typically an instance
    field on the editor that holds this section.

    Visual rules:
    - Bottom border: ``1px solid var(--hw-border)``
    - Header label colour: ``--hw-text-expansion`` (special-purpose token, set per theme)
    - Header label size/weight: Quasar's default — ``text-sm font-medium``

    Rule: Do not use ``ui.expansion()`` directly in property panels. Header
    styling is only guaranteed correct via this wrapper. For settings category
    groups use ``hui.category_group()`` instead.

    Usage::

        with hui.expansion_section("Node", icon="settings",
                                   state=self._expansion, panel_key="node:props"):
            # panel content
    """
    is_open = default_open
    if state is not None and panel_key:
        is_open = state.get(panel_key, default_open)

    exp = (
        ui.expansion(label, icon=icon, value=is_open)
        .classes("w-full")
        .style(_BORDER)
        .props('header-class="truncate"')
    )

    if state is not None and panel_key:
        exp.on(
            "update:modelValue",
            lambda e, k=panel_key, s=state: s.update({k: e.args}),
        )

    with exp:
        yield exp


# ──────────────────────────────────────────────────────────────────────────────
# 8.12–8.13  Error / Warning / Status Labels
# ──────────────────────────────────────────────────────────────────────────────


def error_label(text: str) -> ui.label:
    """An error message label using ``--hw-danger``.

    Visual rules: ``text-sm p-4``, ``color: var(--hw-danger)``.
    Never use ``text-red-400`` — it is theme-unaware.
    """
    return ui.label(text).classes("hw-text-danger text-sm p-4")


def warning_label(text: str) -> ui.label:
    """A warning message label using ``--hw-warning``.

    Visual rules: ``text-sm p-4``, ``color: var(--hw-warning)``.
    Never use ``text-yellow-400`` — it is theme-unaware.
    """
    return ui.label(text).classes("hw-text-warning text-sm p-4 truncate")


def success_label(text: str) -> ui.label:
    """A success message label using ``--hw-success``.

    Visual rules: ``text-sm p-4``, ``color: var(--hw-success)``.
    """
    return ui.label(text).classes("hw-text-success text-sm p-4 truncate")


def info_label(text: str) -> ui.label:
    """An informational label using ``--hw-info``.

    Visual rules: ``text-sm p-4``, ``color: var(--hw-info)``.
    """
    return ui.label(text).classes("hw-text-info text-sm p-4 truncate")


# ──────────────────────────────────────────────────────────────────────────────
# 8.14  Tag / Badge
# ──────────────────────────────────────────────────────────────────────────────


def tag(text: str, *, color: str = "grey") -> ui.badge:
    """A small metadata tag / badge.

    Visual rules:
    - Quasar badge with ``outline`` prop and ``.text-xs``
    - Named colour via Quasar ``color=`` prop — acceptable exception to the
      no-hardcoded rule because Quasar semantic names map to theme colours

    Usage::

        hui.tag("vision")
        hui.tag("editable", color="green")
    """
    return ui.badge(text).props(f"outline color={color}").classes("text-xs")


COUNT_BADGE_TONES = ("danger", "warning", "info", "success")
"""Status tokens ``count_badge`` accepts, as ``--hw-<tone>``."""


def count_badge(count: int, *, tone: str, floating: bool = False) -> ui.badge:
    """A count filled with a status colour, such as unseen errors or a node's warnings.

    The fill is ``var(--hw-<tone>)`` and the text ``var(--hw-bg-page)``, so the
    count stays legible in every theme: dark on a light status colour, light on
    a dark one. Use ``tag`` for a label; this is for a number that draws the eye.

    Args:
        tone: One of ``COUNT_BADGE_TONES``.
        floating: Pin the badge to the top-right corner of its parent element.

    Raises:
        ValueError: If *tone* is not one of ``COUNT_BADGE_TONES``.

    Usage::

        hui.count_badge(len(unseen), tone="warning")
        with ui.button(icon=hui.icon.warning):
            hui.count_badge(3, tone="danger", floating=True)
    """
    if tone not in COUNT_BADGE_TONES:
        raise ValueError(f"Unknown tone {tone!r}; use one of {COUNT_BADGE_TONES}")
    badge = ui.badge(str(count), color=None).classes("text-xs")
    badge.style(f"background: var(--hw-{tone}); color: var(--hw-bg-page);")
    if floating:
        badge.props("floating")
    return badge


# ──────────────────────────────────────────────────────────────────────────────
# 8.15  Input Field
# ──────────────────────────────────────────────────────────────────────────────


def input_field(
    *,
    label: str | None = None,
    placeholder: str | None = None,
    value: str = "",
    clearable: bool = False,
    autofocus: bool = False,
    on_change: Callable | None = None,
    **kwargs: Any,
) -> ui.input:
    """A standard text input, pre-configured for panel use.

    Visual rules:
    - Props: ``dense`` (standard variant — no ``outlined`` or ``filled``)
    - Classes: ``w-full``
    - Background: ``var(--hw-bg-input)`` (automatic via global CSS)
    - Border: ``var(--hw-border)`` at rest, ``var(--hw-border-strong)`` on hover/focus
    - Focus ring: ``2px solid var(--hw-accent)`` via ``:focus-visible`` (keyboard only)
    - Disabled: pass Quasar ``:disable="True"`` — renders ``opacity: 0.5`` automatically
    - Validation: pass Quasar ``:rules=`` and ``lazy-rules="ondemand"`` — error text
      appears below using ``var(--hw-danger)``; do not use ``hui.error_label()`` inline
    - ``autofocus=True``: focuses the field after a short delay, required for dynamically
      shown containers (e.g. popups) where the HTML autofocus attribute does not fire

    Usage::

        hui.input_field(placeholder="Search…", clearable=True,
                        on_change=lambda e: filter(e.value))
        hui.input_field(label="Port", rules=[lambda v: v.isdigit() or "Must be a number"])
    """
    props = "dense"
    if clearable:
        props += " clearable"

    inp = (
        ui.input(
            label=label,
            placeholder=placeholder,
            value=value,
            on_change=on_change,
            **kwargs,
        )
        .classes("w-full")
        .props(props)
    )

    if autofocus:
        ui.timer(
            # getHtmlElement, not getElementById("c…"): NiceGUI 4 prefixes ids with "ng-".
            0.1,
            lambda: ui.run_javascript(f"getHtmlElement({inp.id})?.focus();"),
            once=True,
        )

    return inp


def number_field(
    *,
    label: str | None = None,
    value: float = 0,
    **kwargs: Any,
) -> ui.number:
    """A standard number input, pre-configured for panel use.

    Visual rules: same as ``hui.input_field`` — ``dense`` (standard variant), ``w-full``.

    Usage::

        hui.number_field(label="posX", value=0)
    """
    return (
        ui.number(
            label=label,
            value=value,
            **kwargs,
        )
        .classes("w-full")
        .props("dense")
    )


def select_field(
    *,
    options: list | dict,
    value: Any = None,
    label: str | None = None,
    min_width: str = "160px",
    on_change: Callable | None = None,
    **kwargs: Any,
) -> ui.select:
    """A standard dropdown select, pre-configured for panel use.

    Visual rules:
    - Props: ``dense`` (standard variant — no ``outlined`` or ``filled``)
    - Classes: ``text-sm``
    - ``min-width: 160px`` by default (override via ``min_width=``)

    ``options`` accepts a list (value == label) or a dict (value -> label),
    matching NiceGUI's ``ui.select``.

    No stacking parameter: the dropdown is a Quasar QMenu (z-6000) and a
    :class:`Popup` card sits *below* that tier, so a select inside a popup
    already opens in front of it. Inside a ``hui.dropdown`` — itself a QMenu
    one rung higher — the enclosing dropdown lifts its own body content
    (``_lift_nested_popups``); callers never opt in. See design-guide.md §2.9.

    Usage::

        hui.select_field(options=["A", "B"], value="A", label="Mode")
        hui.select_field(options={"a": "Option A"}, value="a", label="Mode")
    """
    sel = (
        ui.select(options=options, value=value, label=label, **kwargs)
        .props("dense")
        .classes("text-sm")
        .style(f"min-width: {min_width};")
    )
    if on_change:
        sel.on_value_change(on_change)
    return sel


# ──────────────────────────────────────────────────────────────────────────────
# 8.16  Tabs
# ──────────────────────────────────────────────────────────────────────────────


def tabs(
    *tab_defs: tuple[str, str] | tuple[str, str, str],
    dense: bool = True,
) -> tuple[ui.tabs, list[ui.tab]]:
    """A tab bar, pre-configured with ``hw-tabs`` styling.

    Each ``tab_def`` is a tuple of ``(label, icon)`` or ``(name, label, icon)``.

    Returns ``(tabs_element, [tab_elements])`` so callers can build tab_panels.

    Visual rules:
    - Classes: ``w-full hw-tabs``
    - Props: ``dense no-caps``
    - Tab label font: ``text-xs``
    - Active indicator: ``2px solid var(--hw-accent)`` (bottom bar)
    - Active tab label: ``--hw-text-body``
    - Inactive tab label: ``--hw-text-muted``
    - Tab bar bottom border: ``1px solid var(--hw-border)``
    - Tab hover: ``--hw-bg-hover`` background
    - Overflow: tabs scroll horizontally (QTabs default) — do not truncate or wrap

    Usage::

        tabs_el, [t_graph, t_lib] = hui.tabs(
            ("Graph", "account_tree"),
            ("Library", "widgets"),
        )
        with ui.tab_panels(tabs_el, value=t_graph):
            ...
    """
    props = "dense no-caps" if dense else "no-caps"
    tabs_el = ui.tabs().classes("w-full hw-tabs").props(props)
    tab_els = []
    with tabs_el:
        for td in tab_defs:
            if len(td) == 3:
                name, label, icon = td
                tab_els.append(ui.tab(name=name, label=label, icon=icon))
            else:
                label, icon = td
                tab_els.append(ui.tab(label, icon=icon))
    return tabs_el, tab_els


# ──────────────────────────────────────────────────────────────────────────────
# Additional helpers
# ──────────────────────────────────────────────────────────────────────────────


def separator(*, vertical: bool = False) -> ui.separator:
    """A plain themed rule, coloured by ``--hw-separator``.

    Use when you need a divider without a label and without the top margin
    added by ``hui.section_divider()``. Prefer ``hui.section_divider()`` in
    most contexts; use this only where the extra margin would break a tight layout.

    Args:
        vertical: Draw a vertical line between items in a row, as tall as the row.

    Example::

        hui.separator()  # between rows of a column
        with ui.row():
            ui.button("A")
            hui.separator(vertical=True)  # between items of a row
            ui.button("B")
    """
    if vertical:
        return ui.separator().props("vertical").classes("mx-1")
    return ui.separator()


def section_divider(text: str | None = None):
    """A visual break between sections.

    If ``text`` is given, renders a ``hui.section_label`` (uppercase tracking label).
    Otherwise renders a plain ``ui.separator`` with ``mt-3`` top margin.

    Usage::

        hui.section_divider("ADVANCED")  # labelled divider
        hui.section_divider()            # plain separator
    """
    if text:
        section_label(text)
    else:
        ui.separator().classes("mt-3")


# ──────────────────────────────────────────────────────────────────────────────
# Category Group (settings expansion)
# ──────────────────────────────────────────────────────────────────────────────


@contextmanager
def category_group(label: str, *, default_open: bool = True):
    """A collapsible category header for settings field groups inside a ``compact-fields`` container.

    This is distinct from ``hui.expansion_section`` (which is for property
    panel scopes with state persistence). Use this for settings field grouping
    only — not for general panel sections.

    If label is ``"root"`` (case-insensitive), renders a plain column without a
    header (the root category convention).

    Visual rules:
    - Props: ``dense dense-toggle``
    - Header class: ``hw-section-label py-0 min-h-[24px]``
    - Default open: ``True``
    - No state persistence (categories always reset to open on rebuild)

    Usage::

        with hui.category_group("Advanced"):
            # field rows
        with hui.category_group("root"):
            # rendered without a header
    """
    if label.lower() == "root":
        with ui.column().classes("w-full sf-field-list") as col:
            yield col
        return

    display = label.replace("_", " ").replace(".", " / ").title()
    with (
        ui.expansion(display, value=default_open)
        .classes("w-full")
        .props('dense dense-toggle header-class="hw-section-label py-0 min-h-[24px] truncate"')
    ):
        # Field rows go into an sf-field-list column so they get the same uniform
        # vertical gap as the root-category rows (the expansion content slot itself
        # has no flex gap).
        with ui.column().classes("w-full sf-field-list") as col:
            yield col


# ──────────────────────────────────────────────────────────────────────────────
# 8.23  Dialog Chrome
# ──────────────────────────────────────────────────────────────────────────────


@contextmanager
def dialog_card(width: str | None = None):
    """A themed modal card for use inside ``ui.dialog()``.

    Applies the correct dialog chrome: elevated background, strong border,
    md border-radius, and popup shadow — all via ``--hw-*`` tokens so the card
    is theme-aware.

    Use as the second context manager in the NiceGUI dialog idiom::

        with ui.dialog() as dlg, hui.dialog_card("w-[480px]"):
            # content here

    Args:
        width: Optional Tailwind width class (e.g. ``"w-[480px]"``).
               If omitted the card is sized by its content.

    Visual rules (§8.23):
    - Background: ``var(--hw-bg-elevated)``
    - Border: ``1px solid var(--hw-border-strong)``
    - Border-radius: 8px (``md`` tier)
    - Shadow: ``var(--hw-popup-shadow)``

    The card carries the ``hw-panel`` class, so all ``.hw-text-*`` utility
    classes and Quasar field colour overrides defined in the shell CSS apply
    inside it exactly as they do in regular panels.
    """
    classes = f"hw-panel {width}" if width else "hw-panel"
    with (
        ui.card()
        .classes(classes)
        .style(
            "background: var(--hw-bg-elevated);"
            " border: 1px solid var(--hw-border-strong);"
            " border-radius: 8px;"
            " box-shadow: var(--hw-popup-shadow);"
        ) as card
    ):
        yield card


def dialog_actions(
    on_confirm: Callable,
    on_cancel: Callable,
    *,
    confirm_label: str = "OK",
    cancel_label: str = "Cancel",
) -> ui.button:
    """A standardised action row for modal dialogs; returns the confirm button.

    Renders a right-aligned row with a Cancel button and a confirm button.
    The confirm button is styled with ``var(--hw-positive)`` for theme-aware
    positive emphasis. Both buttons are ``flat dense``.

    Call this inside a ``hui.dialog_card()`` context::

        with ui.dialog() as dlg, hui.dialog_card("w-[480px]"):
            # ... content ...
            hui.dialog_actions(on_confirm=dlg.close, on_cancel=dlg.close)

    Args:
        on_confirm: Callback for the confirm (OK) button.
        on_cancel:  Callback for the cancel button.
        confirm_label: Label for the confirm button (default ``"OK"``).
        cancel_label:  Label for the cancel button (default ``"Cancel"``).
    """
    with action_row().classes("mt-2"):
        ui.button(cancel_label, on_click=on_cancel).props("flat dense")
        return confirm_button(confirm_label, on_click=on_confirm)


def action_row() -> ui.row:
    """The right-aligned row of buttons that ends a dialog, popup or flow step.

    The row carries the class ``hw-action-row``, by which a test finds the buttons that
    close a dialog by their place in it rather than by their words.

    Usage::

        with hui.action_row():
            ui.button("Close", on_click=popup.close).props("flat dense")
            hui.confirm_button("Apply", on_click=apply)
    """
    return ui.row().classes("hw-action-row w-full justify-end gap-2")


def confirm_button(label: str, *, on_click: Callable | None = None) -> ui.button:
    """The button that carries out a dialog's or flow step's intent, in ``var(--hw-positive)``.

    Usage::

        with hui.action_row():
            hui.confirm_button("Publish", on_click=publish)
    """
    return ui.button(label, on_click=on_click).props("flat dense").classes("hw-confirm-btn")


# ──────────────────────────────────────────────────────────────────────────────
# Internal helpers
# ──────────────────────────────────────────────────────────────────────────────


def clipboard_script(value: str) -> str:
    """JS that copies ``value``, evaluating to a promise of whether the copy worked.

    The promise resolves to ``true`` once the copy is made and to ``false`` when
    the browser refuses it, never rejecting: a write the Clipboard API rejects
    (the page lacks focus, or the permission is denied) and a fallback that
    fails or raises are all ``false``. ``navigator.clipboard`` needs a secure
    context, which ``localhost`` and ``127.0.0.1`` satisfy over plain http but
    a LAN address does not, so a studio reached at ``http://192.168.1.5:8124``
    falls back to a hidden ``<textarea>`` and ``document.execCommand('copy')``.
    The text area is removed from the page whatever the fallback does. See
    :func:`perform_copy` for reporting the result.

    ``value`` is JSON-encoded rather than interpolated, so quotes and newlines
    in a token or source text are safe.
    """
    encoded = _json.dumps(value)
    return f"""(async function () {{
    const text = {encoded};
    if (navigator.clipboard && window.isSecureContext) {{
        try {{
            await navigator.clipboard.writeText(text);
            return true;
        }} catch (error) {{
            return false;
        }}
    }}
    const area = document.createElement('textarea');
    try {{
        area.value = text;
        area.setAttribute('readonly', '');
        area.style.position = 'fixed';
        area.style.top = '-1000px';
        document.body.appendChild(area);
        area.select();
        return document.execCommand('copy');
    }} catch (error) {{
        return false;
    }} finally {{
        // The text area holds the copied value, so it never stays in the page.
        area.remove();
    }}
}})()"""


async def perform_copy(value: str) -> None:
    """Run the clipboard script and tell the user what happened.

    Separate from the button so the outcome handling is testable without
    driving a browser — and because the failure path is the one that matters
    and is the hardest to reach in a test environment (every local run is a
    secure context). Public so callers building a custom copy affordance
    (e.g. an ``icon_action`` in a table row) get the same success/failure
    notify behaviour as :func:`code_snippet` and :func:`info_row`.
    """
    try:
        copied = await ui.run_javascript(clipboard_script(value))
    except Exception:
        copied = False

    if copied:
        ui.notify("Copied to clipboard")
    else:
        ui.notify(
            "Could not copy — your browser blocks clipboard access on this "
            "connection. Select the text and copy it manually, or serve the "
            "studio over HTTPS.",
            type="negative",
        )


def _copy_button(value: str) -> ui.button:
    """Small copy-to-clipboard button used internally by info_row and code_snippet.

    The click handler is async and awaits the result: a silent no-op is this
    feature's known failure mode outside a secure context (see
    ``clipboard_script``), so the outcome is always reported.
    """

    async def _on_click(_event=None, _value: str = value) -> None:
        await perform_copy(_value)

    return (
        ui.button(icon=AppIcon.copy, on_click=_on_click)
        .props("flat round dense size=xs")
        .tooltip("Copy to clipboard")
    )
