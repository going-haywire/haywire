# packages/haywire-core/src/haywire/ui/app/shell.py
"""AppShell renders the workspace layout for a single browser session.

It is a layout container that hosts five :class:`Slot` subclass instances
(ACTION/CONTEXT as :class:`IconSlot`, EDIT/INFO as :class:`TabSlot`, ASIDE as
:class:`AsideSlot`). The shell
orchestrates editor reveal/open operations across them, handles workspace
layout DOM construction (TopBar, StatusBar, resizable dividers), and delegates
context-change events to each slot for their independent poll/draw cycles.

Each slot owns its own editor wrappers, area container, and active-wrapper
lifecycle. The shell's role is layout chrome and orchestration only; business
logic lives inside the slots themselves.

The AppShell is created once per browser session from within a NiceGUI page
handler. The haywire-studio package is responsible for constructing the
Session and calling AppShell.render().
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import fields
from functools import partial
from pathlib import Path
from typing import TYPE_CHECKING, Any, Literal, cast

from nicegui import ui

from haywire.core.registry.lifecycle_event import LifeCycleEvent
from haywire.core.session.context import SessionContext
from haywire.core.signals import (
    AgentConnected,
    AgentDisconnected,
    BroadcastClose,
    Close,
    FarmhandActivity,
    PresenceChanged,
    Reveal,
    RevealSignal,
    RosterChanged,
)
from haywire.ui import elements as hui
from haywire.ui.app.slot import Slot
from haywire.ui.components.access_gate import AccessGate
from haywire.ui.components.keymap import KeymapListener
from haywire.ui.editor.identity import SlotName
from haywire.ui.elements.path_fit import PATH_FIT_CSS
from haywire.ui.keymap import build_keymap, report_new_keymap_problems
from haywire.ui.themes.workbench import BaseTheme

logger = logging.getLogger(__name__)

# Seconds the "access changed" notice stays readable before the page reloads.
_TIER_RELOAD_DELAY_S = 1.5


def _pygments_doc_css() -> str:
    """Pygments token CSS for code blocks inside the .hw-cm-doc panel and .hw-doc Markdown.

    markdown2's fenced-code-blocks extra emits `.codehilite` wrappers with
    pygments token classes. The hover tooltips are raw-DOM (not ui.markdown), so
    NiceGUI's per-element codehilite CSS never applies there — generate it here,
    and for .hw-doc too, so both draw code alike.
    """
    try:
        from pygments.formatters import HtmlFormatter

        selectors = [".hw-cm-doc .codehilite", ".hw-doc .codehilite"]
        return HtmlFormatter(nobackground=True).get_style_defs(selectors)
    except Exception:  # pragma: no cover - pygments always present via markdown2
        return ""


if TYPE_CHECKING:
    from haywire.core.access import AccessTier
    from haywire.core.session.session import Session
    from haywire.core.settings.value import SettingValue
    from haywire.ui.app.aside_slot import AsideSlot
    from haywire.ui.editor.base import BaseEditor
    from haywire.ui.editor.registry import EditorRegistry


def identity_text(principal: str | None, tier: AccessTier) -> str:
    """StatusBar label — ``alice · admin``, or empty when authentication is off.

    This label is what makes the vanish-on-denial behaviour humane rather than
    mysterious: a principal who cannot see an editor has one place that explains
    why, instead of a padlock on every control (ADR 0027).
    """
    return f"{principal} · {tier.value}" if principal else ""


def _canvas_position(value: Any) -> tuple[float, float] | None:
    """Return ``value`` as an ``(x, y)`` pair, or ``None`` unless it is a two-number list or tuple."""
    if not isinstance(value, (list, tuple)) or len(value) != 2:
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value):
        return None
    return (float(value[0]), float(value[1]))


def last_seen_text(seconds: float) -> str:
    """Relative recency for an agent chip.

    Deliberately relative rather than a green dot: MCP's ``ping`` is optional,
    so a binary indicator can be wrong while "last seen 40s ago" cannot.
    """
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{int(seconds // 60)}m ago"
    return f"{int(seconds // 3600)}h ago"


def _active_slot_css() -> str:
    """Return CSS lighting the bars of the slot named by ``<html data-hw-active-slot>``."""
    rules = []
    for slot in SlotName:
        scope = f'html[data-hw-active-slot="{slot.value}"] [data-hw-slot="{slot.value}"]'
        selectors = ", ".join(
            f"{scope} {target}"
            for target in (".hw-slot-bar", ".hw-slot-header", ".hw-icon-bar-tabs .q-tab--active")
        )
        # !important: the bars carry their resting background inline.
        rules.append(
            f" {selectors} {{ background: var(--hw-slot-bar-bg-active, var(--hw-bg-elevated)) !important; }}"
        )
    return "".join(rules)


ACTIVE_SLOT_CSS = _active_slot_css()

# Static, theme-independent CSS for every haywire surface. Module-level so
# surfaces other than the shell reuse it verbatim: the haybale-share panel
# harness (barn/haybale-share/haybale_share/_flow/__main__.py) and the test
# harness (tests/ui/harness/routes.py).
STATIC_CSS = (
    # The OVERLAY LADDER — every app-global layer that portals to <body> and
    # so genuinely competes. NOT theme tokens: stacking order is structural,
    # not a user-swappable colour. See design-guide.md §2.9.
    #
    # Derived from one external constant, --hw-z-quasar-interaction (6000):
    # Quasar hardcodes QMenu and QDialog both at 6000 and arbitrates between
    # them by DOM order. It exposes no custom property for this, so the app
    # restates it here and every rung below is a calc() on it, read by
    # popup.vue (the popup's rungs) and .hw-menu-over-menu / flyout.FLYOUT_Z:
    # a Quasar upgrade that moves the tier is one edit. Their literal
    # fallbacks apply only on a page without this stylesheet.
    #
    # The ladder stops below Quasar's feedback tier (QTooltip 9000,
    # QNotification 9500): a toast or tooltip stays visible over any app
    # overlay. 9000 is the budget, not a rung.
    #
    # A Popup sits below the interaction tier, so a plain ui.context_menu() or
    # ui.select inside one opens over its card with no lift.
    " :root {"
    "   --hw-z-quasar-interaction: 6000;"
    "   --hw-z-popup-backdrop: calc(var(--hw-z-quasar-interaction) - 1000);"
    "   --hw-z-popup: calc(var(--hw-z-quasar-interaction) - 999);"
    "   --hw-z-menu-over-menu: calc(var(--hw-z-quasar-interaction) + 1);"
    " }"
    # A flyout is a QMenu opened from inside another QMenu; both default to
    # the interaction tier, so a nested one ties with its parent and wins
    # only on portal insertion order. One rung up breaks the tie explicitly.
    " .hw-menu-over-menu { z-index: var(--hw-z-menu-over-menu, 6001); }"
    # Page background
    " body, .q-page, .q-tab-panels { background: var(--hw-bg-page) !important; }"
    # Layout
    " .nicegui-content { padding: 0 !important; max-width: none !important;"
    " height: 100vh !important; overflow: hidden !important; }"
    " .q-tab-panels > .q-panel-parent > .q-panel.scroll"
    " { overflow: hidden !important; }"
    # Tab-style slot bar (main and bottom slots)
    " .hw-slot-bar-tabs .q-tab { color: var(--hw-text-muted) !important; }"
    " .hw-slot-bar-tabs .q-tab--active { color: var(--hw-text-body) !important; }"
    " .hw-slot-bar-tabs .q-tab__indicator { background: var(--hw-accent) !important; }"
    " .hw-slot-bar-tabs .q-tab__label { font-size: 12px; }"
    # Overflow arrows (outside-arrows): the only affordance that more tabs
    # exist than fit. No background: they show the bar's, resting or lit.
    " .hw-slot-bar-tabs .q-tabs__arrow {"
    "   color: var(--hw-text-muted) !important;"
    "   width: 22px;"
    " }"
    " .hw-slot-bar-tabs .q-tabs__arrow:hover { color: var(--hw-text-body) !important; }"
    # Quasar keeps a disabled arrow in the layout at 0.3 opacity; hiding it
    # would reflow the whole bar on every scroll to an end.
    " .hw-slot-bar-tabs .q-tabs__arrow--faded { opacity: 0.25 !important; }"
    # Shortcut hints (hui.key_hint) draw both spellings; the keymap listener
    # flags the platform on <html>, and an unflagged page reads as non-mac.
    ' html[data-hw-platform="mac"] .hw-keys-other, html:not([data-hw-platform="mac"]) .hw-keys-mac'
    " { display: none; }"
    # Generic toolbar buttons (hui.toolbar_button helper).
    " .hw-shell-toolbar-btn {"
    "   color: var(--hw-text-muted) !important;"
    "   border-radius: 10px;"
    "   transition: background-color 0.15s ease, color 0.15s ease, box-shadow 0.15s ease;"
    " }"
    " .hw-shell-toolbar-btn:hover {"
    "   background: var(--hw-bg-elevated) !important;"
    "   color: var(--hw-text-body) !important;"
    " }"
    " .hw-shell-toolbar-btn .q-icon { color: inherit !important; }"
    " .hw-shell-toolbar-btn-active {"
    "   background: var(--hw-bg-elevated) !important;"
    "   color: var(--hw-accent) !important;"
    "   box-shadow: inset 0 0 0 1px var(--hw-accent);"
    " }"
    # Vertical icon-bar tabs (IconSlot) — Quasar q-tabs in vertical
    # orientation. Uses the same muted/body/accent palette as the
    # horizontal tab bar (.hw-slot-bar-tabs above). The indicator
    # side (left vs right edge of the active tab) is controlled by
    # the q-tabs `indicator-color` and `align` props plus a class
    # variant on the bar itself.
    # Force vertical layout: NiceGUI's q-tabs in vertical mode
    # leaves q-tabs__content with `row no-wrap` flex classes, so
    # the tabs render horizontally clipped inside a narrow bar.
    # We override to a column and center each tab horizontally.
    " .hw-icon-bar-tabs.q-tabs--vertical {"
    "   flex-direction: column !important;"
    "   align-items: stretch !important;"
    " }"
    " .hw-icon-bar-tabs.q-tabs--vertical .q-tabs__content {"
    "   flex-direction: column !important;"
    "   align-items: stretch !important;"
    "   width: 100%;"
    " }"
    " .hw-icon-bar-tabs .q-tab { color: var(--hw-text-muted) !important;"
    "   min-height: 40px; padding: 0;"
    "   width: 100%;"
    " }"
    " .hw-icon-bar-tabs .q-tab__content {"
    "   justify-content: center !important;"
    "   width: 100%;"
    " }"
    # An empty q-tab__label still occupies layout space inside the
    # `row no-wrap` content, shifting the icon left of true centre.
    # Remove it from the flow when we render icon-only tabs.
    " .hw-icon-bar-tabs .q-tab__label { display: none !important; }"
    " .hw-icon-bar-tabs .q-tab:hover { color: var(--hw-text-body) !important; }"
    " .hw-icon-bar-tabs .q-tab--active { color: var(--hw-text-body) !important; }"
    " .hw-icon-bar-tabs .q-tab__indicator { background: var(--hw-accent) !important; }"
    # Size both Quasar's own tab icon (the `icon=` arg path) and a
    # child `.q-icon` an editor draws via `draw_tab` — the latter
    # lacks the `q-tab__icon` class, so without this it would fall
    # back to the default (smaller) ui.icon size.
    " .hw-icon-bar-tabs .q-tab__icon,"
    " .hw-icon-bar-tabs .q-tab__content .q-icon { font-size: 22px; }"
    # All editor area containers and their child text.
    # .hw-cm-isolate wrappers (CodeMirror editors) are excluded so that
    # the CodeMirror theme controls all token colours uncontested.
    " .hw-panel, .hw-panel *:not(.hw-cm-isolate):not(.hw-cm-isolate *)"
    " { color: var(--hw-text-body); }"
    # Make CodeMirror fill its flex container so height is flexible.
    " .hw-cm-isolate .cm-editor { height: 100%; }"
    # Quasar colours a separator by its light/dark mode, which the shell does not use.
    " .q-separator { background: var(--hw-separator, var(--hw-border)) !important; }"
    # Expansion items inside area editors (PropertiesEditor, etc.)
    " .hw-panel .q-expansion-item {"
    "   background: var(--hw-panel-header-0-bg, transparent);"
    " }"
    " .hw-panel .q-expansion-item__header { color: var(--hw-text-expansion) !important; }"
    " .compact-fields .q-expansion-item {"
    "   background: var(--hw-panel-header-1-bg, transparent);"
    " }"
    " .hw-panel .q-expansion-item__content {"
    "   padding: 0.25rem 0.5rem !important;"
    "   gap: 0 !important;"
    " }"
    # NiceGUI 3.x wraps expansion content in .nicegui-expansion-content which
    # sits INSIDE q-expansion-item__content and independently gets padding:1rem
    # from nicegui.css. Override it across all hw-panel expansions so the inner
    # wrapper doesn't add its own indent on top of the Quasar container's padding.
    " .hw-panel .nicegui-expansion-content {"
    "   padding: 0 !important;"
    "   gap: 0 !important;"
    " }"
    # In compact-fields contexts, also zero the Quasar container so indentation
    # does not compound across nested expansion levels.
    " .compact-fields .q-expansion-item__content {"
    "   padding: 0 !important;"
    "   gap: 0 !important;"
    " }"
    " .hw-panel .q-expansion-item__content::before,"
    " .hw-panel .q-expansion-item__content::after {"
    "   display: none !important;"
    " }"
    # hw-use-props-color opts a q-icon out of the dim rule so Quasar color= prop works freely
    " .hw-panel .q-icon:not(.connection-pin):not(.hw-use-props-color)"
    " { color: var(--hw-text-dim) !important; }"
    # Semantic text helpers — use these instead of fixed Tailwind grays in UI chrome
    " .hw-text-body  { color: var(--hw-text-body) !important; }"
    " .hw-text-muted { color: var(--hw-text-muted) !important; }"
    " .hw-text-dim   { color: var(--hw-text-dim) !important; }"
    # Drag-resize handles between areas
    " .hw-area-divider { background: transparent; transition: background-color 0.15s; }"
    " .hw-area-divider:hover { background-color: var(--hw-accent) !important; }"
    " .hw-area-vdivider { background: transparent; transition: background-color 0.15s; }"
    " .hw-area-vdivider:hover { background-color: var(--hw-accent) !important; }"
    # Outlined select borders — Quasar uses a pseudo-element, not color inheritance
    " .hw-panel .q-field--outlined .q-field__control:before"
    " { border-color: var(--hw-border) !important; }"
    " .hw-panel .q-field--outlined:hover .q-field__control:before"
    " { border-color: var(--hw-border-strong) !important; }"
    " .hw-panel .q-field__control { background: var(--hw-bg-input) !important; }"
    # Selection chips (use-chips selects) — Quasar's default grey chip is
    # too low-contrast on the elevated field background. Paint the whole
    # chip with the accent colour and on-accent text so it reads as a
    # clear 'selected' token. Target the chip, its content wrapper, and
    # the remove icon; Quasar colours each separately.
    " .hw-panel .q-field .q-chip,"
    " .hw-panel .q-field .q-chip .q-chip__content {"
    "   background: var(--hw-accent) !important;"
    "   color: var(--hw-text-on-accent) !important;"
    " }"
    " .hw-panel .q-field .q-chip .q-chip__icon,"
    " .hw-panel .q-field .q-chip .q-icon {"
    "   color: var(--hw-text-on-accent) !important;"
    " }"
    # Field label — dim it so an empty field's label doesn't read like an
    # entered value (both inherit body colour otherwise). Brighten to the
    # accent when the field is focused, matching the focus underline.
    " .hw-panel .q-field__label { color: var(--hw-text-muted) !important; }"
    " .hw-panel .q-field--highlighted .q-field__label"
    " { color: var(--hw-accent) !important; }"
    # Standard (non-outlined) field underline — override currentColor to use border token
    " .hw-panel .q-field--standard .q-field__control:before"
    " { border-bottom-color: var(--hw-border) !important; }"
    " .hw-panel .q-field--standard:hover .q-field__control:before"
    " { border-bottom-color: var(--hw-border-strong) !important; }"
    # Focus: accent underline animation + elevated background (matches NumberDrag)
    " .hw-panel .q-field--standard.q-field--highlighted .q-field__control:after"
    " { background: var(--hw-accent) !important; }"
    " .hw-panel .q-field--standard.q-field--highlighted .q-field__control"
    " { background: var(--hw-bg-elevated) !important; }"
    # Dropdown menus — portal outside their parent, so must be targeted globally
    " .q-menu { background: var(--hw-bg-elevated) !important;"
    " border: 1px solid var(--hw-border-strong) !important; }"
    " .q-menu .q-item { color: var(--hw-text-body) !important; }"
    " .q-menu .q-item--active { color: var(--hw-accent) !important; }"
    " .q-menu .q-item:hover { background: var(--hw-bg-surface) !important; }"
    # A hui flyout or dropdown wears the context-menu Popup's frame
    # (`.hw-popup-card` / `.hw-popup-content` in popup.vue), so the same rows
    # look the same whichever of the two hosts them.
    " .q-menu.hw-menu-card {"
    "   border-radius: 8px;"
    "   box-shadow: var(--hw-popup-shadow);"
    "   padding: 8px;"
    " }"
    # ── Menu rows: the ONE place a menu command's text style and colour live ──
    # `hui.menu_row` carries `.hw-menu-row`, and `hui.submenu_row` IS one, so a
    # command and the submenu row beside it cannot drift. Every value reads a
    # `--hw-menu-row-*` token with a semantic fallback, so a WorkbenchTheme
    # restyles every menu in the app without touching element code.
    #
    # Keyed on the row's own class, never on an ancestor: a flyout QMenu portals
    # to <body>, so a `.hw-panel`-scoped rule (the q-icon dim rule above) styles
    # a row inside a popup and misses the identical row inside a flyout — which
    # is how one menu ended up with three different colours.
    " .hw-menu-row {"
    "   padding: 0.25rem 0.5rem;"
    "   border-radius: 4px;"
    "   cursor: pointer;"
    "   flex-wrap: nowrap;"
    # A command reads as one line or not at all — the same reason QBtn menu
    # rows carried Quasar's `no-wrap` prop. Without it a label wraps to two
    # lines the moment the menu's intrinsic width lands a pixel short.
    "   white-space: nowrap;"
    "   font-size: var(--hw-menu-row-font-size, 0.875rem);"
    "   font-weight: var(--hw-menu-row-font-weight, 400);"
    "   text-transform: var(--hw-menu-row-text-transform, none);"
    "   color: var(--hw-menu-row-text, var(--hw-text-body));"
    " }"
    # Excludes the disabled state rather than relying on `pointer-events: none`
    # to suppress it: a blinded row cannot open its own tooltip, and a greyed
    # command is exactly where the user asks why it is greyed.
    " .hw-menu-row:not(.hw-disabled):hover {"
    "   background: var(--hw-menu-row-hover-bg, var(--hw-bg-hover));"
    " }"
    # Same specificity as the `.hw-panel .q-icon:not()…` dim rule above and
    # declared after it, so a menu row's icon follows the menu token in a panel
    # and in a portalled flyout alike.
    " .hw-menu-row .q-icon.hw-menu-row-icon:not(.hw-use-props-color) {"
    "   color: var(--hw-menu-row-icon, var(--hw-text-dim)) !important;"
    "   font-size: var(--hw-menu-row-icon-size, 1.125rem);"
    " }"
    # Keeps pointer events (so `tooltip=` works) — the hover rule above opts
    # out by itself, and `cursor` must be reset because `.hw-menu-row` sets
    # `pointer`. A submenu anchor greyed by `flyout._DISABLED_STYLE` still gets
    # `pointer-events: none` from that INLINE style, which wins over this rule:
    # there it is load-bearing, stopping an empty flyout opening on hover.
    " .hw-menu-row.hw-disabled { opacity: 0.4; cursor: default; }"
    # ── compact-fields utility class ──
    # Apply to any container (panel, node widget area) that needs tight
    # Quasar field rendering.  CSS custom properties allow themes to
    # adjust the values without overriding selectors.
    " :root {"
    "   --hw-compact-gap: 0.25rem;"
    "   --hw-compact-field-h: 26px;"
    "   --hw-compact-row-min-h: 28px;"
    " }"
    " .compact-fields { --nicegui-default-gap: var(--hw-compact-gap); }"
    " .compact-fields .nicegui-row {"
    "   min-height: var(--hw-compact-row-min-h) !important;"
    "   padding-top: 0 !important; padding-bottom: 0 !important;"
    " }"
    " .compact-fields .q-field {"
    "   padding: 0 !important; margin: 0 !important;"
    "   align-items: center !important;"
    " }"
    " .compact-fields .q-field__inner { align-self: center !important; }"
    " .compact-fields .q-field__control {"
    "   height: var(--hw-compact-field-h) !important;"
    "   min-height: var(--hw-compact-field-h) !important;"
    " }"
    " .compact-fields .q-field__control::before,"
    " .compact-fields .q-field__control::after { border: none !important; }"
    " .compact-fields .q-field:not(.q-field--outlined) .q-field__control {"
    "   border: 1px solid var(--hw-border, rgba(255,255,255,0.10)) !important;"
    "   border-radius: 4px !important;"
    " }"
    " .compact-fields .q-field:not(.q-field--outlined) .q-field__control:hover {"
    "   border-color: var(--hw-border-strong, rgba(255,255,255,0.25)) !important;"
    " }"
    " .compact-fields .q-field__marginal {"
    "   height: var(--hw-compact-field-h) !important;"
    " }"
    " .compact-fields .q-field__native {"
    "   padding: 0 4px !important;"
    "   min-height: var(--hw-compact-field-h) !important;"
    "   height: var(--hw-compact-field-h) !important;"
    " }"
    # A chip select grows as its chips wrap onto more rows; one row of chips
    # keeps the compact height, which stays the minimum.
    " .compact-fields .q-select--with-chips .q-field__control,"
    " .compact-fields .q-select--with-chips .q-field__native {"
    "   height: auto !important;"
    " }"
    " .compact-fields .q-field__bottom { display: none !important; }"
    " .compact-fields .q-toggle {"
    "   margin: 0 !important; padding: 0 !important;"
    " }"
    " .compact-fields .q-expansion-item__content {"
    "   padding: 0 0 0 0.5rem !important;"
    " }"
    # ── the absence state of an OPTIONAL[T] field ──
    # Sized and framed exactly like a value widget (NumberDrag's own rule in
    # drag.vue), so a row reads as a field either way and the column doesn't
    # jump when a value is cleared. Two differences carry the meaning: muted
    # italic text says "nothing here" without pretending to be a value, and a
    # persistent action icon says the cell is a control. The icon is always
    # visible, never hover-revealed — a cell that looks inert until you happen
    # to hover it is a control the user never finds.
    " .hw-optional-none {"
    "   display: flex; align-items: center; justify-content: space-between;"
    "   gap: 4px; padding: 0 4px;"
    "   width: 100%; cursor: pointer; user-select: none;"
    "   height: var(--hw-compact-field-h, 26px);"
    "   background: var(--hw-bg-input, rgba(255,255,255,0.06));"
    "   border-bottom: 1px solid var(--hw-border, rgba(255,255,255,0.10));"
    "   transition: background 0.15s, border-color 0.15s;"
    " }"
    # Both children are selected through .hw-optional-none so they outrank the
    # blanket `.hw-panel *` colour rule above on specificity alone — no
    # !important needed.
    " .hw-panel .hw-optional-none .hw-optional-none__text {"
    "   font-size: 12px; font-style: italic;"
    "   color: var(--hw-text-muted, rgba(255,255,255,0.55));"
    " }"
    " .hw-panel .hw-optional-none .hw-optional-none__action {"
    "   font-size: 15px;"
    "   color: var(--hw-text-muted, rgba(255,255,255,0.55));"
    "   transition: color 0.15s;"
    " }"
    " .hw-optional-none:hover {"
    "   border-bottom-color: var(--hw-border-strong, rgba(255,255,255,0.25));"
    "   background: var(--hw-bg-elevated, rgba(255,255,255,0.10));"
    " }"
    " .hw-panel .hw-optional-none:hover .hw-optional-none__action {"
    "   color: var(--hw-accent, #4f8ef7);"
    " }"
    # ── node-card text/widget color forwarding ──
    #
    # Mirrors the .hw-panel color-forwarding block above, rooted at
    # .ui-node-slot instead: a node card's skin sets `color:
    # var(--hw-node-text-color)` on its own root, which reaches plain
    # elements (ui.label) through ordinary inheritance but NOT Quasar's
    # q-field internals (q-field__native, q-field__label, ...) — those paint
    # their own color/background from Quasar's SASS defaults regardless of
    # an ancestor's `color`. Without this block every widget inside a node
    # card (TextWidget, NumberDrag, selects, ...) renders black-on-white,
    # untouched by any theme tier.
    #
    # The text colour falls back through --hw-node-text-color (the skin's own
    # card-root declaration) to --hw-text-body: a bare `var(--hw-text-body)`
    # here would OUTRANK the card's inline `color: var(--hw-node-text-color)`
    # for every descendant — a matched class rule beats plain inheritance
    # regardless of how the ancestor's own value was derived — which would
    # silently flip the node title back onto the workbench token the moment
    # this block exists. The fallback form keeps both live: an explicit
    # node/graph-tier --hw-node-text-color wins here too, and anything that
    # doesn't set it (most Quasar widget internals otherwise have nothing
    # to inherit) falls through to the same body-text token panels use.
    # Every other token below has no node-specific counterpart, so those read
    # the plain semantic var directly — CSS resolves it to whatever tier
    # last declared it at this DOM position (global, graph, or node), since
    # a NodeTheme may now override any token in _CSS_TOKEN_MAP, not just the
    # node_* subset. Scoped strictly to .ui-node-slot, never bare
    # .graph-canvas: a Popup/context menu already carries .hw-panel and may
    # render inside .graph-canvas (e.g. the canvas right-click menu) but
    # outside any .ui-node-slot, so it never matches this block and stays on
    # the workbench tier exclusively.
    " .ui-node-slot, .ui-node-slot *:not(.hw-cm-isolate):not(.hw-cm-isolate *)"
    " { color: var(--hw-node-text-color, var(--hw-text-body)); }"
    " .ui-node-slot .q-field--outlined .q-field__control:before"
    " { border-color: var(--hw-border) !important; }"
    " .ui-node-slot .q-field--outlined:hover .q-field__control:before"
    " { border-color: var(--hw-border-strong) !important; }"
    " .ui-node-slot .q-field__control { background: var(--hw-bg-input) !important; }"
    " .ui-node-slot .q-field .q-chip,"
    " .ui-node-slot .q-field .q-chip .q-chip__content {"
    "   background: var(--hw-accent) !important;"
    "   color: var(--hw-text-on-accent) !important;"
    " }"
    " .ui-node-slot .q-field .q-chip .q-chip__icon,"
    " .ui-node-slot .q-field .q-chip .q-icon {"
    "   color: var(--hw-text-on-accent) !important;"
    " }"
    " .ui-node-slot .q-field__label { color: var(--hw-text-muted) !important; }"
    " .ui-node-slot .q-field--highlighted .q-field__label"
    " { color: var(--hw-accent) !important; }"
    " .ui-node-slot .q-field--standard .q-field__control:before"
    " { border-bottom-color: var(--hw-border) !important; }"
    " .ui-node-slot .q-field--standard:hover .q-field__control:before"
    " { border-bottom-color: var(--hw-border-strong) !important; }"
    " .ui-node-slot .q-field--standard.q-field--highlighted .q-field__control:after"
    " { background: var(--hw-accent) !important; }"
    " .ui-node-slot .q-field--standard.q-field--highlighted .q-field__control"
    " { background: var(--hw-bg-elevated) !important; }"
    " .ui-node-slot .q-icon:not(.connection-pin):not(.hw-use-props-color)"
    " { color: var(--hw-text-dim) !important; }"
    # ── settings-field row spacing ──
    # One explicit, uniform vertical gap between field rows, applied at the
    # list container so every field (scalar or multi-row vector) is spaced
    # identically by construction — independent of each control's intrinsic
    # height or the .nicegui-row min-height. Field rows must NOT add their
    # own margins, or the gaps compound unevenly.
    " :root { --hw-field-gap: 0.15rem; }"
    " .sf-field-list { display: flex !important; flex-direction: column;"
    "   gap: var(--hw-field-gap, 0.15rem) !important; }"
    " .sf-field-list > .nicegui-row { min-height: 0 !important; }"
    # ── settings-field label/control split ──
    # The label takes half the row up to --hw-max-label-width (9rem), the control
    # the rest: 50/50 until the row is twice the maximum, then the label stops.
    " .sf-label  { width: min(50%, var(--hw-max-label-width, 9rem)); flex: none; }"
    " .sf-widget { flex: 1 1 0; min-width: 0; }"
    # ── hui list-item hover + semantic text utilities ──
    " .hw-list-item-hover { transition: background-color 0.15s ease; }"
    " .hw-list-item-hover:hover { background-color: var(--hw-bg-surface) !important; }"
    # hui.list_item(active=True): the selected row of a list that picks one. --hw-bg-active
    # alone is near the dialog card's --hw-bg-elevated in the dark theme, so accent marks it.
    " .hw-list-item--active {"
    "   background: color-mix(in srgb, var(--hw-accent) 18%, transparent);"
    "   box-shadow: inset 3px 0 0 var(--hw-accent);"
    " }"
    " .hw-list-item--active .hw-list-item-label { color: var(--hw-accent) !important; }"
    " .hw-list-item-active { background-color: var(--hw-bg-active) !important; }"
    " .hw-text-danger  { color: var(--hw-danger) !important; }"
    " .hw-text-warning { color: var(--hw-warning) !important; }"
    # An icon's glyph may sit in an inner <span>, which the blanket `.hw-panel *` colour rule
    # matches directly: without this the glyph is body-white whatever colour the icon has.
    " .q-icon > span { color: inherit !important; }"
    " .hw-text-warning-dim { color: var(--hw-warning-dim) !important; }"
    " .hw-text-success { color: var(--hw-success) !important; }"
    " .hw-text-info    { color: var(--hw-info) !important; }"
    " .hw-text-accent  { color: var(--hw-accent) !important; }"
    # ── label hierarchy (design-guide §3.6) ──
    # --hw-inset is the content edge of the surrounding container: a panel list
    # rows its items at px-2, while a popup body or a box already pads its own
    # content, so a section label there must start at the content's own edge.
    " :root { --hw-inset: 0.5rem; --hw-indent-step: 12px; }"
    " .hw-popup-content-col, .q-card.hw-panel, .hw-box { --hw-inset: 0px; }"
    " .hw-heading { font-size: 0.875rem; line-height: 1.25rem; font-weight: 500;"
    "   color: var(--hw-text-body) !important; }"
    " .hw-section-label { font-size: 0.75rem; line-height: 1rem; font-weight: 700;"
    "   letter-spacing: 0.05em; text-transform: uppercase; color: var(--hw-text-dim) !important;"
    "   padding: 0.5rem var(--hw-inset) 0.25rem; }"
    " .hw-box > .hw-section-label:first-child { padding-top: 0; }"
    # Beside an icon in a row, the row places the label.
    " .nicegui-row > .hw-section-label { padding: 0; }"
    # hui.category_group's header: outrank the expansion-header colour above.
    " .hw-panel .q-expansion-item__header.hw-section-label"
    " { color: var(--hw-text-dim) !important; padding-top: 0; padding-bottom: 0; }"
    " .hw-subject { font-size: 0.75rem; line-height: 1rem; font-weight: 500;"
    "   color: var(--hw-text-body) !important; }"
    " .hw-hint { font-size: 0.75rem; line-height: 1rem; color: var(--hw-text-muted) !important; }"
    # hui.filter_chip: quiet at rest, accent when selected; no check icon, so a click never reflows.
    " .q-chip.hw-filter-chip { background: transparent; color: var(--hw-text-muted);"
    "   border: 1px solid var(--hw-border); }"
    " .q-chip.hw-filter-chip.q-chip--selected { background: var(--hw-accent);"
    "   color: var(--hw-text-on-accent); border-color: var(--hw-accent); }"
    " .q-chip.hw-filter-chip .q-chip__icon--left { display: none; }"
    # One step in from where the section label's text starts; nested lists step once more.
    " .hw-indented { padding-left: calc(var(--hw-inset) + var(--hw-indent-step)); }"
    " .hw-indented .hw-indented { padding-left: var(--hw-indent-step); }"
    # hui.confirm_button: the label span sits under the .hw-panel text cascade.
    " .hw-confirm-btn, .hw-confirm-btn * { color: var(--hw-positive) !important; }"
    " .hw-box { border: 1px solid var(--hw-border); border-radius: 4px; padding: 0.5rem;"
    "   background: var(--hw-bg-surface); }"
    # ── hw-tree: quiet, theme-aware Quasar q-tree ──
    # Opt-in via .classes("... hw-tree") on any ui.tree. Quasar draws
    # the connector lines (elbow + vertical guides) as pseudo-element
    # borders using `currentColor` (the bright text colour); recolour
    # them to the faint theme border token so they read as quiet guides
    # instead of stark white lines. Also tightens row density.
    " .hw-tree .q-tree__node-header {"
    "   padding-top: 2px; padding-bottom: 3px;"
    " }"
    " .hw-tree .q-tree__node-collapsible,"
    " .hw-tree .q-tree__node-header {"
    "   border-color: var(--hw-border);"
    " }"
    " .hw-tree .q-tree__node:after,"
    " .hw-tree .q-tree__node-header:before,"
    " .hw-tree .q-tree__node--parent"
    "   > .q-tree__node-collapsible > .q-tree__node-body:after {"
    "   border-color: var(--hw-border);"
    " }"
    # On a popup or dialog card (--hw-bg-elevated) the quiet --hw-border lines all but vanish.
    " .hw-popup-card .hw-tree .q-tree__node-collapsible,"
    " .hw-popup-card .hw-tree .q-tree__node-header,"
    " .hw-popup-card .hw-tree .q-tree__node:after,"
    " .hw-popup-card .hw-tree .q-tree__node-header:before,"
    " .hw-popup-card .hw-tree .q-tree__node--parent"
    "   > .q-tree__node-collapsible > .q-tree__node-body:after,"
    " .q-dialog .hw-tree .q-tree__node-collapsible,"
    " .q-dialog .hw-tree .q-tree__node-header,"
    " .q-dialog .hw-tree .q-tree__node:after,"
    " .q-dialog .hw-tree .q-tree__node-header:before,"
    " .q-dialog .hw-tree .q-tree__node--parent"
    "   > .q-tree__node-collapsible > .q-tree__node-body:after {"
    "   border-color: var(--hw-border-strong);"
    " }"
    # The selected node, as hui.list_item marks its active row: accent tint and text.
    " .hw-tree .q-tree__node-header.q-tree__node--selected {"
    "   background: color-mix(in srgb, var(--hw-accent) 18%, transparent);"
    " }"
    # The .hw-panel cascade colours every descendant, so the label's own elements too.
    " .hw-tree .q-tree__node--selected .q-tree__node-header-content,"
    " .hw-tree .q-tree__node--selected .q-tree__node-header-content * {"
    "   color: var(--hw-accent) !important;"
    " }"
    # CodeMirror completion/hover doc panel — portals to body, so target
    # globally (like .q-menu above). Content is markdown2-rendered HTML.
    " .hw-cm-doc {"
    "   max-width: 480px;"
    "   max-height: 320px;"
    "   overflow: auto;"
    "   padding: 8px 12px;"
    "   font-size: 12px;"
    "   line-height: 1.45;"
    "   color: var(--hw-text-body);"
    " }"
    # Tighten markdown block spacing inside the panel.
    " .hw-cm-doc > :first-child { margin-top: 0; }"
    " .hw-cm-doc > :last-child { margin-bottom: 0; }"
    " .hw-cm-doc p { margin: 0.4em 0; }"
    " .hw-cm-doc h1, .hw-cm-doc h2, .hw-cm-doc h3, .hw-cm-doc h4 {"
    "   margin: 0.6em 0 0.3em; font-size: 12px; font-weight: 600;"
    "   color: var(--hw-text-body);"
    " }"
    # Inline + fenced code: monospace, subtle surface, theme tokens.
    " .hw-cm-doc code {"
    "   font-family: var(--hw-font-mono, monospace);"
    "   font-size: 11.5px;"
    " }"
    " .hw-cm-doc pre {"
    "   margin: 0.4em 0;"
    "   padding: 6px 8px;"
    "   background: var(--hw-bg-input);"
    "   border: 1px solid var(--hw-border);"
    "   border-radius: 4px;"
    "   overflow-x: auto;"
    "   white-space: pre;"
    " }"
    " .hw-cm-doc :not(pre) > code {"
    "   padding: 1px 4px;"
    "   background: var(--hw-bg-input);"
    "   border-radius: 3px;"
    " }"
    # The doc panel's own padding replaces the tooltip wrapper's.
    " .cm-tooltip.cm-completionInfo { padding: 0; }"
    # ── hw-doc: rendered Markdown documentation in an editor ──
    # Opt-in via .classes("... hw-doc") on a ui.markdown. Headings stay near
    # body size so they read as section titles in a narrow slot; code blocks
    # get a bordered surface and scroll sideways instead of running past the
    # slot's edge; inline code gets the same surface.
    " .hw-doc { color: var(--hw-text-body); line-height: 1.5; }"
    " .hw-doc > :first-child { margin-top: 0; }"
    " .hw-doc p, .hw-doc ul, .hw-doc ol { margin: 0.5em 0; }"
    " .hw-doc h1, .hw-doc h2, .hw-doc h3, .hw-doc h4 {"
    "   margin: 1em 0 0.4em; font-size: 14px; font-weight: 600; line-height: 1.3;"
    "   color: var(--hw-text-body);"
    " }"
    " .hw-doc code { font-family: var(--hw-font-mono, monospace); font-size: 12px; }"
    " .hw-doc pre {"
    "   margin: 0.5em 0;"
    "   padding: 8px 10px;"
    "   background: var(--hw-bg-input);"
    "   border: 1px solid var(--hw-border);"
    "   border-radius: 4px;"
    "   overflow-x: auto;"
    "   white-space: pre;"
    " }"
    " .hw-doc .codehilite { background: transparent; }"
    " .hw-doc :not(pre) > code {"
    "   padding: 1px 4px;"
    "   background: var(--hw-bg-input);"
    "   border-radius: 3px;"
    " }"
) + ACTIVE_SLOT_CSS
STATIC_CSS += PATH_FIT_CSS


class AppShell:
    """Renders the workspace layout for a single browser session.

    Structure:
        TopBar          → fixed top row
        Action Area     → IconSlot (left side, vertical icon buttons + active editor)
        Edit Area       → TabSlot (center, tabbed editors)
        Info Area       → TabSlot (split from edit, optional, with fold toggle)
        Aside Area      → AsideSlot (between edit and context, opened from the TopBar toggle)
        Context Area    → IconSlot (right side, vertical icon buttons + active editor)
        StatusBar       → fixed bottom row

    The AppShell does NOT contain business logic. It delegates to:
        - Session for context and state management
        - WorkspaceManager for layout state
        - EditorRegistry for editor instantiation
        - Individual Slot subclasses for their own editor lifecycle
    """

    def __init__(self, session: Session, editor_registry: EditorRegistry):
        """Create the AppShell.

        Args:
            session: The per-session Session object.
            editor_registry: EditorRegistry for looking up and
                instantiating editor types.
        """
        self.session = session
        self._editor_registry = editor_registry

        # Poll/draw orchestrator state — every slot (ACTION, CONTEXT, EDIT,
        # INFO, ASIDE) is a managed :class:`Slot` that owns its area and wrappers.
        self._managed_slots: dict[SlotName, Slot] = {}

        # DOM references -------------------------------------------------------
        self._left_divider: ui.element | None = None  # drag handle between left and main slots
        self._right_divider: ui.element | None = None  # drag handle between main and right slots
        self._bottom_divider: ui.element | None = None  # horizontal drag handle above BottomTabBar
        self._presence_row: ui.element | None = None  # TopBar connected-principal chips
        self._account_menu: object | None = None  # AccountMenuProvider, built lazily
        self._keymap_listener: KeymapListener | None = None  # page-wide key listener
        self._access_gate: AccessGate | None = None  # page-wide level-mode gate
        self._theme_loop: asyncio.AbstractEventLoop | None = None  # loop the page's themes are written from
        self._theme_client: Any = None  # the page's client, which a theme pick and a theme reload write to
        self._tier: AccessTier | None = None  # tier this page was rendered with

        # Bus subscriptions for workspace-mutation commands.
        self._lifecycle_unsubs: list[Callable[[], None]] = []
        # Bus subscriptions of the @reveal_on routing, rebuilt on each editor lifecycle batch.
        self._reveal_unsubs: list[Callable[[], None]] = []

    def _build_initial_theme_css(self) -> str:
        """Build the :root CSS block from the active WorkbenchTheme.

        Returns an empty string when the ``workbench.theme`` setting isn't
        registered (no library declares it) or no workbench themes are
        registered. The app then renders without theme CSS variables —
        visually broken but navigable, so the config issue is surfaced
        in the UI rather than crashing on the first page load.
        """
        context = self.session.context
        settings_registry = context.app.library_service.get_settings_registry()
        theme_registry = context.app.library_service.get_theme_registry()
        try:
            wb_theme_key, _ = settings_registry.resolve("workbench.theme")
        except KeyError:
            logger.warning(
                "AppShell: 'workbench.theme' setting is not registered — "
                "no library declares it. Skipping theme CSS variables; "
                "the app will render with browser defaults."
            )
            return ""
        valid_keys = [k for k in theme_registry.list_workbench_keys() if not k.startswith("__system__:")]
        if not valid_keys:
            logger.warning(
                "AppShell: no workbench themes registered. Skipping theme "
                "CSS variables; the app will render with browser defaults."
            )
            return ""
        if wb_theme_key not in valid_keys:
            wb_theme_key = valid_keys[0]
            settings_registry.set_global("workbench.theme", wb_theme_key)
        context.active_workbench_theme_key = wb_theme_key
        theme = theme_registry.get_workbench(context.active_workbench_theme_key)
        css_vars = theme.to_css_vars()
        # The global node theme overrides the workbench's node tokens. Merged
        # here rather than emitted as a second :root block: one block with the
        # node theme's values already applied is what a later-wins cascade
        # would produce anyway, and it cannot be reordered by accident.
        css_vars.update(self._global_node_theme_vars())
        vars_str = " ".join(f"{k}: {v};" for k, v in css_vars.items())
        return f" :root {{ {vars_str} }}"

    def _global_node_theme_key(self) -> str:
        """The global node theme's registry key; empty when none is set or the setting is unknown."""
        settings_registry = self.session.context.app.library_service.get_settings_registry()
        try:
            key, _ = settings_registry.resolve("ui.node.default.skin.studio_node_theme")
        except KeyError:
            return ""
        return key or ""

    def _global_node_theme_vars(self) -> dict[str, str]:
        """Tier-1 vars from the globally selected node theme, or {} if unset."""
        return self._node_theme_vars(self._global_node_theme_key())

    def _node_theme_vars(self, key: str) -> dict[str, str]:
        """Tier-1 vars of the node theme ``key``, or {} when ``key`` is empty or not registered."""
        if not key:
            return {}
        try:
            theme_registry = self.session.context.app.library_service.get_theme_registry()
            theme = theme_registry.get_node_theme(key)
        except Exception:
            logger.warning("Global node theme could not be resolved; using workbench values")
            return {}
        return theme.to_css_vars()

    def _on_setting_changed(self, name: str, value: SettingValue) -> None:
        """Apply a theme pick on this shell's page, on the page's event loop whatever thread picked."""
        if name == "workbench.theme" and value.value:
            self._on_page_loop(self.apply_workbench_theme, value.value)
        elif name == "ui.node.default.skin.studio_node_theme":
            self._on_page_loop(self.apply_node_theme, value.value or "")

    def apply_node_theme(self, registry_key: str) -> None:
        """Switch the shell's page to the global node theme ``registry_key``; an empty key switches it off.

        The page then shows the active workbench theme's tokens with the node theme's over them,
        as a page loaded afresh does. A token neither theme sets keeps no earlier theme's value.
        Every open page's shell applies a pick of ``ui.node.default.skin.studio_node_theme``, so a
        pick reaches every open page, whichever page or thread made it. Call it on the page's event
        loop, once the shell has rendered.
        """
        try:
            workbench_key = self.session.context.active_workbench_theme_key or ""
            self._write_themes(self._theme_client, workbench_key, registry_key)
        except Exception as e:
            logging.getLogger(__name__).error(f"Failed to apply node theme '{registry_key}': {e}")

    def apply_workbench_theme(self, registry_key: str) -> None:
        """Switch the shell's page to the workbench theme ``registry_key``.

        Sets ``context.active_workbench_theme_key``, which emits its signal. The global node
        theme's tokens stay over the workbench theme's, as on a page loaded afresh. A key that is
        not registered changes nothing. Every open page's shell applies a pick of
        ``workbench.theme``, so a pick reaches every open page, whichever page or thread made it.
        Call it on the page's event loop, once the shell has rendered.
        """
        try:
            context = self.session.context
            theme_registry = context.app.library_service.get_theme_registry()
            theme_registry.get_workbench(registry_key)
            context.active_workbench_theme_key = registry_key
            self._write_themes(self._theme_client, registry_key, self._global_node_theme_key())
            # The assignment above emits SessionContext.active_workbench_theme_key
            # synthetically; subscribers via @redraw_on(SessionContext.active_workbench_theme_key)
            # rebuild on that signal.
        except Exception as e:
            logging.getLogger(__name__).error(f"Failed to apply workbench theme '{registry_key}': {e}")

    def _write_themes(self, client: Any, workbench_key: str, node_key: str) -> None:
        """Write on ``client``'s ``:root`` the workbench theme's tokens with the node theme's over them.

        Every token is cleared first, in the same script, so one the two themes leave out falls back
        to the page's first stylesheet. An empty or unregistered key adds no tokens.
        """
        css_vars: dict[str, str] = {}
        if workbench_key:
            theme_registry = self.session.context.app.library_service.get_theme_registry()
            try:
                css_vars = theme_registry.get_workbench(workbench_key).to_css_vars()
            except KeyError:
                logger.warning(
                    "Workbench theme %r is not registered; writing the node theme alone",
                    workbench_key,
                )
        css_vars.update(self._node_theme_vars(node_key))
        tokens = json.dumps(list(BaseTheme._CSS_TOKEN_MAP.values()))
        values = json.dumps(css_vars)
        client.run_javascript(
            "const style = document.documentElement.style;"
            f"for (const token of {tokens}) style.removeProperty(token);"
            f"for (const [token, value] of Object.entries({values})) style.setProperty(token, value);"
        )

    def render(self) -> None:
        """Build the complete workspace layout into the current NiceGUI page."""
        # Remove NiceGUI's default content padding so the shell fills the viewport.
        # Area-level tab panels must not scroll — editors own their scroll behaviour.
        # CSS vars are injected from the active WorkbenchTheme (no body.body--dark block).
        ui.add_css(self._build_initial_theme_css() + STATIC_CSS + _pygments_doc_css())
        self._mount_theme_writes()

        # Subscription to Workspace-mutation handlers.
        self._lifecycle_unsubs.append(self.session.subscribe(Reveal, self._reveal_editor))
        # Bare RevealSignal subclasses, routed by @reveal_on on editor classes.
        self._subscribe_reveal_on_editors()
        self._lifecycle_unsubs.append(self.session.subscribe(Close, self._close_payload))
        self._lifecycle_unsubs.append(self.session.subscribe(BroadcastClose, self._close_payload))
        self._lifecycle_unsubs.append(
            self.session.subscribe(PresenceChanged, lambda _s: self._render_presence())
        )
        # An agent principal starting or finishing a tool call. Same row, same
        # redraw: FarmhandActivity carries no payload precisely so that both
        # signals can share one "re-read and repaint" handler.
        self._lifecycle_unsubs.append(
            self.session.subscribe(FarmhandActivity, lambda _s: self._render_presence())
        )
        # An agent arriving or aging out. The row is rebuilt from live state,
        # so the principal payload goes unused here.
        self._lifecycle_unsubs.append(
            self.session.subscribe(AgentConnected, lambda _s: self._render_presence())
        )
        self._lifecycle_unsubs.append(
            self.session.subscribe(AgentDisconnected, lambda _s: self._render_presence())
        )

        # Drag-resize handlers for left/middle/right/bottom panels. These use JavaScript
        # to set inline styles on the fly for immediate response and to avoid conflicts
        # with NiceGUI's re-rendering.
        # The dividers are only visible when their adjacent panel is visible,
        # so they won't interfere with mouse events when not needed.
        #
        # The slot id/name tokens the JS uses (DOM ids `hw-slot-<value>` and the
        # `slot:` field emitted back) are derived from SlotName so JS and Python
        # agree by construction — the JS never hand-types a slot string. The
        # inbound `slot` value is re-validated in _on_slot_resize via SlotName(...).
        _slot_js_consts = (
            f'var HW_SLOT_ACTION = "{SlotName.ACTION.value}";'
            f'var HW_SLOT_CONTEXT = "{SlotName.CONTEXT.value}";'
            f'var HW_SLOT_INFO = "{SlotName.INFO.value}";'
            f'var HW_SLOT_ASIDE = "{SlotName.ASIDE.value}";'
        )
        ui.add_head_html(
            """<script>
(function () {
  """
            + _slot_js_consts
            + """
  var drag = null;
  // The NiceGUI element id of a slot panel, found by its DOM id, or null.
  function elementIdOf(panel) {
    if (typeof mounted_app === "undefined" || !mounted_app) return null;
    var elements = Vue.toRaw(mounted_app.elements);
    for (var id in elements) {
      if (elements[id].props && elements[id].props.id === panel.id) return id;
    }
    return null;
  }
  // Size the dragged panel. Since NiceGUI 4.2 Vue gets an element's server style as an
  // object and writes every key of it again on each re-render, so a width or height
  // written into the DOM alone snaps back to the server's. The value goes into
  // NiceGUI's copy of the style too, raw so it causes no render
  // (.insights/feedback_nicegui42_style_reapplied.md).
  function setSize(property, value) {
    drag.panel.style[property] = value;
    var element = drag.elementId === null ? null : mounted_app.elements[drag.elementId];
    var style = element && Vue.toRaw(element.style);
    if (style && property in style) style[property] = value;
  }
  // Horizontal (.hw-area-divider) resizes the action, aside or context slot; the
  // edit slot fills remaining space. Vertical (.hw-area-vdivider) resizes the info slot.
  // Dividers are only present in the DOM when their slot is visible, so
  // retracted slots are unreachable by drag — re-open an icon slot by
  // clicking any of its icons, the info slot via its tabs, or the aside
  // slot via its top-bar toggle.
  document.addEventListener("mousedown", function (e) {
    var hdiv = e.target.closest ? e.target.closest(".hw-area-divider") : null;
    var vdiv = e.target.closest ? e.target.closest(".hw-area-vdivider") : null;
    if (!hdiv && !vdiv) return;
    e.preventDefault();
    e.stopPropagation();
    if (hdiv) {
      var isLeft = hdiv.classList.contains("hw-area-divider-left");
      var slotName = isLeft ? HW_SLOT_ACTION
        : hdiv.classList.contains("hw-area-divider-aside") ? HW_SLOT_ASIDE : HW_SLOT_CONTEXT;
      var panel = document.getElementById("hw-slot-" + slotName);
      if (!panel) return;
      var startW = panel.getBoundingClientRect().width;
      panel.style.flex = "none";
      drag = { panel: panel, elementId: elementIdOf(panel), vertical: false, slotName: slotName,
               isLeft: isLeft, startPos: e.clientX, startSize: startW, minSize: 150 };
      setSize("width", startW + "px");
      document.body.style.cursor = "col-resize";
    } else {
      var panel = document.getElementById("hw-slot-" + HW_SLOT_INFO);
      if (!panel) return;
      var startH = panel.getBoundingClientRect().height;
      panel.style.flex = "none";
      panel.style.minHeight = "0";
      drag = { panel: panel, elementId: elementIdOf(panel), vertical: true, slotName: HW_SLOT_INFO,
               startPos: e.clientY, startSize: startH, minSize: 80 };
      setSize("height", startH + "px");
      document.body.style.cursor = "row-resize";
    }
    document.body.style.userSelect = "none";
  }, true);
  document.addEventListener("mousemove", function (e) {
    if (!drag) return;
    if (drag.vertical) {
      var dy = e.clientY - drag.startPos;
      var newH = Math.max(drag.minSize, drag.startSize - dy);
      setSize("height", newH + "px");
    } else {
      var dx = e.clientX - drag.startPos;
      var newW = Math.max(drag.minSize, drag.startSize + (drag.isLeft ? dx : -dx));
      setSize("width", newW + "px");
    }
  }, true);
  document.addEventListener("mouseup", function () {
    if (!drag) return;
    if (drag.vertical) {
      var finalH = parseInt(drag.panel.style.height, 10) || drag.startSize;
      drag.panel.style.flex = "0 0 " + finalH + "px";
      emitEvent("hw-slot-resize", { slot: drag.slotName, size: finalH });
    } else {
      var finalW = parseInt(drag.panel.style.width, 10) || drag.startSize;
      drag.panel.style.flex = "0 1 " + finalW + "px";
      emitEvent("hw-slot-resize", { slot: drag.slotName, size: finalW });
    }
    drag = null;
    document.body.style.cursor = "";
    document.body.style.userSelect = "";
  }, true);
})();
</script>"""
        )

        # Drag-resize event emitted by the JS handler above.
        ui.on("hw-slot-resize", lambda e: self._on_slot_resize(e))

        # A pinch (or Ctrl+scroll) is a wheel with ctrlKey set. Zoom is a graph-canvas
        # gesture (pan.vue handles it first, on bubble); anywhere else — popups, panels,
        # Quasar menus — the browser would zoom the whole page. Cmd/Ctrl +/- still does.
        # passive: false is required — window wheel listeners default to passive.
        ui.add_head_html(
            """<script>
window.addEventListener("wheel", function (e) {
  if (e.ctrlKey) e.preventDefault();
}, { passive: false });
</script>"""
        )

        # Pin and widget tooltips on node cards (add_pin_tooltip) are drawn by this script.
        from haywire.ui.hover_tip import add_hover_tip_script

        add_hover_tip_script()

        snapshot = self.session.workspace_manager.snapshot

        with ui.column().classes("w-full gap-0").style("height: 100vh; overflow: hidden;"):
            # ----------------------------------------------------------------
            # TopBar
            # ----------------------------------------------------------------
            self._render_topbar()

            # ----------------------------------------------------------------
            # Main content row (Left slot + Main slot + Right slot)
            # flex-wrap: nowrap is critical for drag-resize: without it, slots
            # wrap to the next line instead of shrinking when widths change.
            # ----------------------------------------------------------------
            with (
                ui.row()
                .classes("w-full gap-0 no-wrap")
                .style("flex: 1; overflow: hidden; min-height: 0; flex-wrap: nowrap;")
            ):
                # ---------------- Action slot (left edge) ----------------
                left_slot = self._build_managed_slot(SlotName.ACTION, bar_place="left")
                # Slot wrapper lives inside main_content_row; slot renders bar + area into it.
                left_wrapper = ui.element("div").style("height: 100%;")
                left_slot.render(left_wrapper)

                self._left_divider = (
                    ui.element("div")
                    .classes("hw-area-divider hw-area-divider-left flex-shrink-0")
                    .style("width: 5px; height: 100%; cursor: col-resize;")
                )
                self._left_divider.set_visibility(left_slot.visible)
                left_slot._on_visibility_change = self._left_divider.set_visibility

                # ---------------- Main + Bottom ----------------
                with (
                    ui.column()
                    .classes("gap-0")
                    .style("flex: 1; height: 100%; overflow: hidden; min-width: 0;") as main_col
                ):
                    main_col._props["id"] = "hw-slot-edit-container"
                    main_data = snapshot.get(SlotName.EDIT, {})
                    if main_data.get("editors") or self._editor_registry.get_by_default_slot(SlotName.EDIT):
                        main_slot = self._build_managed_slot(SlotName.EDIT, bar_place="top")
                        main_slot.render(main_col)
                    else:
                        ui.label("No editor").classes("hw-text-muted p-4")

                    bottom_data = snapshot.get(SlotName.INFO, {})
                    if bottom_data.get("editors") or self._editor_registry.get_by_default_slot(
                        SlotName.INFO
                    ):
                        self._bottom_divider = (
                            ui.element("div")
                            .classes("hw-area-vdivider w-full flex-shrink-0")
                            .style("height: 5px; cursor: row-resize;")
                        )
                        bottom_slot = self._build_managed_slot(SlotName.INFO, bar_place="top", foldable=True)
                        self._bottom_divider.set_visibility(bottom_slot.visible)
                        bottom_slot.render(main_col)
                        bottom_slot._on_visibility_change = self._bottom_divider.set_visibility

                # ---------------- Aside slot (between edit and context) ----------------
                # Always built (closed by default): its toggle is always in the top bar.
                self._aside_divider = (
                    ui.element("div")
                    .classes("hw-area-divider hw-area-divider-aside flex-shrink-0")
                    .style("width: 5px; height: 100%; cursor: col-resize;")
                )
                aside_slot = cast("AsideSlot", self._build_managed_slot(SlotName.ASIDE, bar_place="top"))
                self._aside_divider.set_visibility(aside_slot.visible)
                aside_wrapper = ui.element("div").style("height: 100%;")
                aside_slot.render(aside_wrapper)
                aside_slot._on_visibility_change = self._aside_divider.set_visibility
                aside_slot.render_toggle(self._aside_toggle_box)

                # ---------------- Context slot (right edge) ----------------
                right_data = snapshot.get(SlotName.CONTEXT, {})
                if right_data.get("active_key") or self._editor_registry.get_by_default_slot(
                    SlotName.CONTEXT
                ):
                    self._right_divider = (
                        ui.element("div")
                        .classes("hw-area-divider hw-area-divider-right flex-shrink-0")
                        .style("width: 5px; height: 100%; cursor: col-resize;")
                    )
                    right_slot = self._build_managed_slot(SlotName.CONTEXT, bar_place="right")
                    self._right_divider.set_visibility(right_slot.visible)
                    right_wrapper = ui.element("div").style("height: 100%;")
                    right_slot.render(right_wrapper)
                    right_slot._on_visibility_change = self._right_divider.set_visibility

            # ----------------------------------------------------------------
            # StatusBar
            # ----------------------------------------------------------------
            self._render_statusbar()

        self._mount_keymap_listener()
        self._mount_access_gate()
        self._mount_tier_watch()
        # Last, so it follows every message the build above queued.
        self._stamp_synced()

    @staticmethod
    def _stamp_synced() -> None:
        """Queue the ``data-hw-synced`` stamp on ``<body>``, the page's readiness mark for scripted clients.

        Value writes during the build queue ``updateValue`` messages that reach the browser
        only once the websocket connects; input typed before they land is overwritten. The
        server delivers its messages in order, so a stamp queued after the whole build lands
        after all of them: from then on input is safe and the page shows what the build
        drew. Tests and documentation scenes wait for it, as they do on harness pages
        (``tests/ui/harness/nav.py``, ``goto_ready``).
        """
        ui.run_javascript("document.body.dataset.hwSynced = '1'")

    def _save_workspace_layout(self) -> None:
        """Save the workspace layout, or tell a principal below edit that saving needs edit access."""
        if not self.session.context.can_edit():
            ui.notify("Saving the layout needs edit access", type="warning", position="top-right")
            return
        self.session.app_state.save_workspace(shell=self)
        ui.notify("Workspace saved", position="top-right")

    def _render_topbar(self) -> None:
        """Render the top bar with global controls."""
        with (
            ui.row()
            .classes("w-full items-center px-3 gap-3 hw-panel")
            .style(
                "height: 48px; min-height: 48px;"
                " background: var(--hw-bg-surface); border-bottom: 1px solid var(--hw-border);"
            )
        ):
            ui.label("Haywire").classes("font-bold text-lg hw-text-body")

            # The layout file is one per project, so saving it is an edit.
            if self.session.context.can_edit():
                ui.button(
                    icon=hui.icon.save,
                    on_click=self._save_workspace_layout,
                ).props("flat round dense").tooltip("Save workspace layout")

            def _on_check_updates() -> None:
                from haywire.ui.modals.update_dialog import open_update_dialog

                open_update_dialog(Path.cwd())

            ui.button(
                icon="autorenew",
                on_click=_on_check_updates,
            ).props("flat round dense").tooltip("Check for Haywire updates")

            ui.space()

            # Filled by the ASIDE slot once it is built (see render()).
            self._aside_toggle_box = ui.row().classes("items-center gap-1")

            self._presence_row = ui.row().classes("items-center gap-1")
            self._render_presence()

            self._render_account_icon()

    def _render_statusbar(self) -> None:
        """Render the status bar at the bottom."""
        with (
            ui.row()
            .classes("w-full items-center px-3 gap-2")
            .style(
                "height: 24px; min-height: 24px; background: var(--hw-statusbar-bg);"
                " border-top: 1px solid var(--hw-border);"
            )
        ):
            hui.hint(f"Session: {self.session.session_id[:8]}...")

            from haywire.core.update import startup_mismatch

            notice = startup_mismatch(Path.cwd() / "pyproject.toml")
            if notice:
                ui.label(notice).classes("text-xs").style("color: var(--hw-warning);")

            from haywire.core.access import resolve_tier

            principal = self.session.context.principal
            label = identity_text(principal, resolve_tier(principal))
            if label:
                ui.space()
                hui.hint(label).classes("px-2")

    def _render_account_icon(self) -> None:
        """The ``account_circle`` button at the right end of the TopBar."""
        from haywire.ui.app.account_menu import AccountMenuProvider

        provider = AccountMenuProvider(
            context=self.session.context,
            session=self.session,
            panel_registry=self.session.context.app.library_service.get_panel_registry(),
        )
        self._account_menu = provider

        button = (
            ui.button(icon="account_circle")
            .props("flat round dense")
            .classes("hw-account-icon")
            .tooltip("Account")
        )
        button.on(
            "click",
            lambda event: provider.open(
                (event.args.get("clientX", 0), event.args.get("clientY", 0) + 20)
                if isinstance(event.args, dict)
                else (0, 0)
            ),
        )

    def _render_presence(self) -> None:
        """Chips for every connected principal — users first, then agents.

        Visible to everyone, not admin-only: in a crew setting, knowing who else
        is connected is useful to all, and it discloses nothing beyond "these
        roster entries are online" to people already inside the trust boundary.
        """
        if self._presence_row is None:
            return

        from haywire.core.access.presence import collect_presence

        # DI accessor, not self.session._session_manager — reaching into a
        # private attribute of Session would couple the shell to its internals.
        from haywire.core.di.context import get_session_manager

        self._presence_row.clear()
        with self._presence_row:
            for entry in collect_presence(get_session_manager()):
                icon = "smart_toy" if entry.kind == "agent" else "person"
                detail = (
                    last_seen_text(entry.last_seen_seconds)
                    if entry.kind == "agent"
                    else (f"{entry.sessions} tabs" if entry.sessions > 1 else "connected")
                )
                with ui.row().classes("items-center gap-1 px-2 hw-presence-chip"):
                    ui.icon(icon).classes("text-xs")
                    ui.label(entry.name).classes("text-xs")
                    # Only while a tool is actually in flight. An idle agent's
                    # chip stays exactly as wide as it was before this feature,
                    # so the TopBar does not reflow on every call.
                    if entry.running_tool:
                        hui.hint(entry.running_tool)
                    # The tooltip stays a one-liner: identity and liveness only.
                    # Anything list-shaped goes to the activity editor, reached
                    # from the account menu — the chip is core's and must not
                    # know which library owns that editor.
                    ui.tooltip(f"{entry.tier.value} · {detail}")

    def _build_managed_slot(
        self,
        slot_name: SlotName,
        bar_place: Literal["left", "right", "top", "bottom"] = "left",
        foldable: bool = False,
        on_visibility_change=None,
    ) -> Slot:
        """Construct and cache a Slot for ``slot_name`` from the workspace snapshot.

        ACTION / CONTEXT → IconSlot. EDIT / INFO → TabSlot. ASIDE → AsideSlot,
        closed and 360px wide unless the snapshot says otherwise.
        """
        from haywire.ui.app.aside_slot import AsideSlot
        from haywire.ui.app.icon_slot import IconSlot
        from haywire.ui.app.tab_slot import TabSlot

        snapshot = self.session.workspace_manager.snapshot
        data = snapshot.get(slot_name, {})

        cls: type[Slot]
        if slot_name in (SlotName.ACTION, SlotName.CONTEXT):
            cls = IconSlot
        elif slot_name is SlotName.ASIDE:
            cls = AsideSlot
        else:
            cls = TabSlot
        # The ACTION slot is always built, but its area starts collapsed
        # unless the snapshot or registry actually has something to show,
        # so an idle ACTION slot doesn't reserve empty space.
        initial_visible = True
        if slot_name is SlotName.ACTION:
            initial_visible = bool(
                data.get("active_key") or self._editor_registry.get_by_default_slot(slot_name)
            )
        size = 300
        if slot_name is SlotName.ASIDE:
            initial_visible = False
            size = 360
        slot = cls(
            session=self.session,
            name=slot_name,
            registry=self._editor_registry,
            bar_place=bar_place,
            foldable=foldable,
            on_visibility_change=on_visibility_change,
            visible=initial_visible,
            size=size,
        )
        slot.populate_from_snapshot(data)
        self._managed_slots[slot_name] = slot
        return slot

    def cleanup(self) -> None:
        """Detach all managed slots and drop the shell's subscriptions.

        Called by the session when the browser disconnects so that slot
        lifecycle subscribers, the shell's own workspace-mutation
        subscriptions and its theme-setting subscriptions don't leak across sessions.
        """
        for unsub in self._lifecycle_unsubs:
            unsub()
        self._lifecycle_unsubs.clear()
        self._release_reveal_on_editors()
        for slot in self._managed_slots.values():
            slot.cleanup()
        self._managed_slots.clear()

    # ------------------------------------------------------------------
    # Keyboard shortcuts
    # ------------------------------------------------------------------

    def _mount_keymap_listener(self) -> None:
        """Mount the page's key listener and keep its keymap current.

        The keymap and the ``@reveal_on`` routing are rebuilt whenever the
        editor registry reports a lifecycle batch; the subscription ends with
        ``cleanup``. The registry hands each batch over on the event loop. A tier change does not
        rebuild it: the page reloads instead (``_on_roster_changed``), which builds a fresh keymap.
        """
        self._keymap_listener = KeymapListener(
            on_command=self._on_key_command, on_target=self._on_key_target
        )
        self._rebuild_keymap()
        self._editor_registry.add_batch_event_subscriber(self._on_editor_lifecycle)
        self._lifecycle_unsubs.append(
            lambda: self._editor_registry.remove_batch_event_subscriber(self._on_editor_lifecycle)
        )

    def _mount_theme_writes(self) -> None:
        """Write this page's themes on each pick, and again when a theme batch adds or reloads either class.

        A pick is a write of ``workbench.theme`` or ``ui.node.default.skin.studio_node_theme``, from
        any page or thread. A batch that brings neither the active workbench theme's class nor the
        global node theme's changes nothing, and neither does one that removes it. A pick or a batch
        arriving off the event loop is written on the loop the page was built on. The subscriptions
        end with ``cleanup``.
        """
        # Captured before the subscriptions, which may fire from another thread at once.
        try:
            self._theme_loop = asyncio.get_running_loop()
        except RuntimeError:
            self._theme_loop = None
        self._theme_client = ui.context.client
        settings_registry = self.session.context.app.library_service.get_settings_registry()
        for key in ("workbench.theme", "ui.node.default.skin.studio_node_theme"):
            settings_registry.subscribe(key, self._on_setting_changed)
            self._lifecycle_unsubs.append(
                partial(settings_registry.unsubscribe, key, self._on_setting_changed)
            )
        registry = self.session.context.app.library_service.get_theme_registry()
        registry.add_batch_event_subscriber(self._on_theme_lifecycle)
        self._lifecycle_unsubs.append(
            lambda: registry.remove_batch_event_subscriber(self._on_theme_lifecycle)
        )

    def _on_page_loop(self, callback: Callable[..., None], *args: Any) -> None:
        """Call ``callback(*args)`` on the page's loop: at once when already on it or when none runs."""
        loop = self._theme_loop
        if loop is None or not loop.is_running():
            callback(*args)
            return
        try:
            on_loop = asyncio.get_running_loop() is loop
        except RuntimeError:
            on_loop = False
        if on_loop:
            callback(*args)
            return
        # A setting and a ThemeRegistry batch arrive on the thread that wrote them (an agent's tool,
        # the file watcher's), unlike an EditorRegistry batch, which hops to the loop itself; the
        # page's client and the session's signals are written from the loop.
        loop.call_soon_threadsafe(callback, *args)

    def _on_theme_lifecycle(self, events: list[LifeCycleEvent]) -> None:
        keys = {event.registry_key for event in events if event.is_successful_event()}
        self._on_page_loop(self._reapply_themes, keys)

    def _reapply_themes(self, keys: set[str]) -> None:
        """Write the active workbench and node themes on ``:root`` again when ``keys`` holds either's key."""
        workbench_key = self.session.context.active_workbench_theme_key
        node_key = self._global_node_theme_key()
        if not ({workbench_key, node_key} & keys):
            return
        self._write_themes(self._theme_client, workbench_key or "", node_key)

    def _mount_tier_watch(self) -> None:
        """Record the tier this page was rendered with and reload the page when a roster change alters it.

        The subscription ends with ``cleanup``.
        """
        # Imported here so tests can patch haywire.core.access.resolve_tier.
        from haywire.core.access import resolve_tier

        self._tier = resolve_tier(self.session.context.principal)
        # Captured now: the signal may arrive outside any slot context.
        self._tier_client = ui.context.client
        self._lifecycle_unsubs.append(self.session.subscribe(RosterChanged, self._on_roster_changed))

    def _on_roster_changed(self, _signal: RosterChanged) -> None:
        """Notify and reload this page when the roster changed its principal's tier; otherwise do nothing."""
        from haywire.core.access import resolve_tier

        tier = resolve_tier(self.session.context.principal)
        if tier == self._tier:
            return
        self._tier = tier
        client = self._tier_client
        with client:
            ui.notify("Your access changed — reloading")
        # The page's layout is a stable element: the timer dies with the page.
        with client.layout:
            ui.timer(_TIER_RELOAD_DELAY_S, ui.navigate.reload, once=True)

    def _mount_access_gate(self) -> None:
        """Mount the page's level-mode gate and keep its session mode on ``SessionContext.level_mode``.

        The subscription ends with ``cleanup``.
        """
        gate = AccessGate(session_mode=self.session.context.level_mode)
        self._access_gate = gate
        # On the class a signal field is its signal type; its annotation types the instance value.
        self._lifecycle_unsubs.append(
            self.session.subscribe(
                cast(Any, SessionContext.level_mode),
                lambda _s: gate.set_session_mode(self.session.context.level_mode),
            )
        )

    def _on_editor_lifecycle(self, _events: list[LifeCycleEvent]) -> None:
        """Rebuild the keymap and reveal routing; the editor registry delivers each batch on the loop."""
        self._on_editors_changed()

    def _on_editors_changed(self) -> None:
        """Rebuild what this page derives from the registered editor classes: keymap and reveal routing."""
        self._rebuild_keymap()
        self._subscribe_reveal_on_editors()

    def _rebuild_keymap(self) -> None:
        """Build this session's keymap, store it on the context and push it to the key listener."""
        context = self.session.context
        editor_classes = {
            key: cls for key in self._editor_registry.list_names() if (cls := self._editor_registry.get(key))
        }
        keymap = build_keymap(editor_classes, context.can_access)
        report_new_keymap_problems(keymap)
        listener = self._keymap_listener
        with listener.client if listener is not None else nullcontext():
            context.keymap = keymap
            if listener is not None:
                listener.set_keymap(keymap.to_client())

    def _on_key_command(self, payload: dict[str, Any]) -> None:
        """Publish the ``EditorCommand`` a key press or paste in the browser resolved to.

        A command in the keymap's ``denied`` is not published; the user is told
        which access it needs.

        Args:
            payload: ``{"command_id", "binding_id", "position", "text"}`` as
                reported by ``KeymapListener``.
        """
        keymap = self.session.context.keymap
        command_id: str = payload.get("command_id") or ""
        command_cls = keymap.commands.get(command_id) if keymap is not None else None
        denied_cls = keymap.denied.get(command_id) if keymap is not None else None
        if denied_cls is not None:
            listener = self._keymap_listener
            with listener.client if listener is not None else nullcontext():
                ui.notify(f"{denied_cls.label} needs {denied_cls.requires.value} access", type="warning")
            return
        if command_cls is None:
            logger.debug("Key command %r is not in this session's keymap; ignored", command_id)
            return
        kwargs: dict[str, Any] = {
            "binding_id": payload["binding_id"],
            "position": _canvas_position(payload.get("position")),
        }
        if any(f.name == "text" for f in fields(command_cls)):
            kwargs["text"] = payload.get("text") or ""
        self.session.publish(command_cls(**kwargs))

    def _on_key_target(self, payload: dict[str, Any]) -> None:
        """Point key commands at the editor binding the browser reports as targeted."""
        self.session.context.target_binding_id = payload["binding_id"]

    def collect_snapshot(self) -> dict:
        """Collect current slot state into a snapshot dict for persistence."""
        return {slot_name: slot.to_snapshot() for slot_name, slot in self._managed_slots.items()}

    # ------------------------------------------------------------------
    # Workspace-mutation handlers (bus subscribers)
    # ------------------------------------------------------------------

    def _subscribe_reveal_on_editors(self) -> None:
        """Subscribe one shell handler per signal type any editor CLASS declares.

        The class-level half of the reveal machinery (see
        :func:`haywire.core.session.handlers.reveal_on`). Walking registered
        *classes* rather than live instances is the whole point: an
        ``ON_PAYLOAD`` editor has no instance until a tab exists, so an
        instance-level subscription could never open the first one.

        Several editor classes may declare the same signal; all of them are
        offered it, and each decides via its own hook. A call replaces the
        subscriptions of the one before, so the routing follows the classes
        registered now; ``cleanup`` releases them.
        """
        from haywire.core.session.handlers import discover_reveal_handlers

        self._release_reveal_on_editors()

        by_signal: dict[type, list[type[BaseEditor]]] = {}
        for key in self._editor_registry.list_names():
            editor_cls = self._editor_registry.get(key)
            if editor_cls is None:
                continue
            for signal_type in discover_reveal_handlers(editor_cls):
                by_signal.setdefault(signal_type, []).append(editor_cls)

        for signal_type, editor_classes in by_signal.items():
            handler = partial(self._dispatch_reveal_signal, editor_classes)
            self._reveal_unsubs.append(self.session.subscribe(signal_type, handler))

    def _release_reveal_on_editors(self) -> None:
        """Drop the bus subscriptions of the ``@reveal_on`` routing."""
        for unsub in self._reveal_unsubs:
            unsub()
        self._reveal_unsubs.clear()

    def _dispatch_reveal_signal(self, editor_classes: list[type[BaseEditor]], command: RevealSignal) -> None:
        """Offer one ``RevealSignal`` to each class that declared ``@reveal_on``.

        Each class's hook runs first — it may seed session state the revealed
        editor's ``draw()`` then reads, and returns False to veto. Only
        non-vetoing classes are revealed. A raising hook is logged and skipped
        rather than taking the other candidates down with it.
        """
        from haywire.core.session.handlers import discover_reveal_handlers

        for editor_cls in editor_classes:
            method_name = discover_reveal_handlers(editor_cls).get(type(command))
            if method_name is None:
                continue
            try:
                proceed = getattr(editor_cls, method_name)(self.session.context, command)
            except Exception:
                logger.exception(
                    "AppShell: @reveal_on hook %s.%s raised; skipping reveal",
                    editor_cls.__name__,
                    method_name,
                )
                continue
            if proceed:
                self._reveal_editor(command, editor_cls)

    def _reveal_editor(self, command: RevealSignal, editor_cls: type[BaseEditor] | None = None) -> None:
        """Ensure the editor described by ``command`` is active in its default slot.

        Resolves the target slot from the editor's ``class_identity.default_slot``
        and delegates to :meth:`Slot.reveal`, which does find-or-add-then-activate
        uniformly across IconSlot and TabSlot. Publishes nothing itself: the
        reveal answers a signal already propagating.

        ``editor_cls`` is supplied by the ``@reveal_on`` dispatcher for a bare
        :class:`RevealSignal`, which names no editor; a :class:`Reveal` carries
        its own.
        """
        from haywire.ui.editor.identity import OpenBehavior

        if editor_cls is None:
            if not isinstance(command, Reveal):
                logger.warning(
                    f"AppShell: reveal of {type(command).__name__} names no editor "
                    "and none was resolved, skipping"
                )
                return
            editor_cls = command.editor
        editor_key = editor_cls.class_identity.registry_key

        slot_name = editor_cls.class_identity.default_slot

        slot = self._managed_slots.get(slot_name) if slot_name else None
        if slot is None:
            # EDIT, INFO and CONTEXT are built only when an editor for them existed at page build.
            logger.warning(
                f"AppShell: reveal_editor '{editor_key}' targets slot '{slot_name}' "
                "which is not hostable in the active workspace, skipping reveal"
            )
            return

        opens = editor_cls.class_identity.opens
        if opens is OpenBehavior.ON_PAYLOAD and command.binding_id is None:
            logger.warning(
                f"AppShell: reveal of opens='on_payload' editor '{editor_key}' "
                f"requires a binding_id; dropping."
            )
            return

        slot.reveal(command, editor_cls)

    def _close_payload(self, command: Close) -> None:
        """Close every wrapper bound to ``command.binding_id`` across all slots.

        Subscribed to both :class:`Close` (local) and :class:`BroadcastClose`
        (cross-session) — both carry a ``binding_id`` field.
        """
        binding_id = command.binding_id
        if not binding_id:
            return
        for slot in self._managed_slots.values():
            slot.close_tabs_for(binding_id)

    def _on_slot_resize(self, event) -> None:
        """Dispatch ``hw-slot-resize`` events from the drag JS to the target slot.

        The JS emits ``{slot: SlotName.value, size: int}`` (action/context/info/aside).
        NiceGUI delivers the payload in ``event.args`` as a dict. The raw slot
        string is the JS bridge's only untyped boundary, so it is coerced back
        to :class:`SlotName` here — an unknown value raises ``ValueError`` and is
        treated as malformed. Unknown or malformed payloads are ignored silently:
        a drag gesture that races a slot removal shouldn't raise.
        """
        args = getattr(event, "args", None)
        if not isinstance(args, dict):
            return
        raw_slot = args.get("slot")
        size = args.get("size")
        if not raw_slot or not isinstance(size, (int, float)):
            return
        try:
            slot_name = SlotName(raw_slot)
        except ValueError:
            return
        slot = self._managed_slots.get(slot_name)
        if slot is None:
            return
        slot.set_size(int(size))
