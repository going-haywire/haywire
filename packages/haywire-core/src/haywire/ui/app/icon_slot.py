"""IconSlot — the Slot subclass for the ACTION / CONTEXT slots.

Renders a horizontal row with a narrow vertical bar (48px) of icon buttons on
one side and the area ``ui.tab_panels`` on the other.

Collapse/expand follows the VS Code activity-bar idiom: clicking the active
icon collapses the area; clicking any icon while collapsed re-expands it
(switching to that editor). There is no separate fold-toggle button.
``set_visible`` hides only the area — the icon bar always stays rendered, so
the icons remain clickable to re-expand a collapsed slot.

The side the bar renders on is configured via the ``bar_place`` constructor
arg (unchanged directional values): ``"left"`` places the bar before the area
(used by the ACTION slot); ``"right"`` places it after (CONTEXT slot /
ContextBar).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import ClassVar, Literal

from nicegui import ui

from haywire.ui.app.slot import Slot


class IconSlot(Slot):
    """Icon-driven slot for the ACTION and CONTEXT shell slots.

    Notes:
        The bar holds one icon button per wrapper. Clicking an icon switches
        to it (``switch_to`` → ``on_focus`` via ``Slot._activate``); clicking
        the active icon collapses the area, and clicking any icon while
        collapsed re-expands it — the VS Code activity-bar idiom, handled in
        :meth:`Slot._on_bar_item_clicked`. A programmatic :meth:`reveal` into a
        collapsed icon slot auto-expands it (see :attr:`_expands_on_reveal`).
        The bar is never hidden by ``set_visible`` — only the area is — so the
        icons stay clickable in both expanded and collapsed states.
    """

    # Reveal into a collapsed icon slot should pop it open so the user sees
    # the editor they triggered (TabSlot leaves this False — its area is never
    # collapsed by an icon-click gesture).
    _expands_on_reveal: ClassVar[bool] = True

    _ORIENTATION: ClassVar[Literal["horizontal", "vertical"]] = "horizontal"

    def __init__(self, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._footer_renderer: Callable[[], None] | None = None

    def set_footer(self, renderer: Callable[[], None] | None) -> None:
        """Install a renderer for the bar's footer region.

        Framework chrome that is not an editor tab, shaped as a region rather
        than a single hook so a second icon (settings, in the VS Code idiom)
        does not need a new seam. No slot sets one today: the account icon it
        was made for sits in the TopBar.
        """
        self._footer_renderer = renderer

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def render(self, parent: ui.element) -> None:
        """Build ``[bar | area]`` (or ``[area | bar]``) inside ``parent``."""
        with parent:
            row = (
                ui.row()
                .classes("gap-0 no-wrap")
                .style("height: 100%; overflow: hidden;")
                .props(f'data-hw-slot="{self.name.value}"')
            )

        if self._bar_place == "left":
            with row:
                self._render_bar_column()
                self._area_parent_box = self._create_content_box()
        else:
            with row:
                self._area_parent_box = self._create_content_box()
                self._render_bar_column()

        self._render_area_contents(self._area_parent_box)
        self._area_parent_box.set_visibility(self._visible)

    def _render_bar_contents(self) -> None:
        """Re-entrant bar content renderer — call after clearing ``_bar_container``.

        Renders a vertical ``ui.tabs`` — one ``ui.tab`` per wrapper. Quasar
        owns the active indicator (free transition animation; the indicator
        strip sits on the inner edge of the tabs container, which is the
        area-facing side by virtue of the row layout in :meth:`render`).

        There is no fold-toggle button: collapse/expand is driven by clicking
        the icons themselves (VS Code activity-bar idiom), see
        :meth:`Slot._on_bar_item_clicked`.
        """
        # Filter to wrappers with a registered editor class this principal may
        # see — binding_id is the tab value for stable per-(key, binding_id)
        # routing.
        renderable = self._accessible_bindings()
        if renderable:
            # Indicator side: q-tabs in vertical mode places the indicator on
            # the inner edge of the active tab. Quasar's `switch-indicator`
            # prop flips it to the opposite edge. The bar's area-facing side
            # is the side OPPOSITE its placement — left-slot bar has its area
            # on the right, so the indicator should be on the right edge of
            # the tabs container (no `switch-indicator` needed since q-tabs
            # in vertical mode defaults to the right edge for left-aligned
            # tabs). For a right-slot bar we flip with `switch-indicator`.
            active_wrapper = self._active if self._active in renderable else renderable[0]
            tab_props = "vertical no-caps inline-label align=center"
            if self._bar_place == "right":
                tab_props += " switch-indicator"

            # No ``on_change`` handler: the per-tab ``click`` below is the sole
            # driver of switch / collapse / expand. Wiring ``on_change`` too would
            # race the click — q-tabs updates its value (firing on_change →
            # switch_to) *before* the click handler runs, so the click handler
            # would then see the just-switched tab as the active one and collapse
            # the slot on a plain cross-tab click. Quasar still moves its own
            # visual ``value`` on click; the next ``_refresh_bar`` re-syncs the
            # highlight to the true active editor (``tabs.value = active_tab``).
            tabs = (
                ui.tabs()
                .props(tab_props)
                .classes("w-full hw-icon-bar-tabs")
                .style("background: transparent;")
            )
            active_tab = None
            with tabs:
                for wrapper in renderable:
                    # ui.tab defaults label to `name` when label is None; pass
                    # label="" so the binding_id doesn't render as text under
                    # the icon. The editor draws its own icon (and tooltip) via
                    # render_tab_into; the slot owns only the tab shell, the
                    # active indicator, and the dirty marker.
                    tab = ui.tab(name=wrapper.editor_binding_id, label="")
                    self._stamp_bar_item(tab, wrapper)
                    # Per-tab click drives switch / collapse / expand. Fires on
                    # every click — including a re-click of the already-active
                    # icon (the fold gesture), which a tabs ``on_change`` would
                    # swallow.
                    tab.on("click", lambda _e, bid=wrapper.editor_binding_id: self._on_bar_item_clicked(bid))
                    with tab:
                        # Slot-owned chrome: dirty marker — a small corner dot,
                        # rendered for every editor including custom overrides.
                        # Either flag means work would be lost on close.
                        if wrapper.state is not None and (
                            wrapper.state.is_dirty or wrapper.state.is_unsaved
                        ):
                            ui.icon("circle").classes("hw-tab-dirty").style(
                                "position: absolute; top: 4px; right: 4px; font-size: 8px; "
                                "color: var(--hw-text-body);"
                            )
                        # Editor-owned interior: icon (+ tooltip) by default.
                        wrapper.render_tab_into(orientation="vertical")
                    if wrapper is active_wrapper:
                        active_tab = tab
            if active_tab is not None:
                tabs.value = active_tab

        if self._footer_renderer is not None:
            ui.space()
            self._footer_renderer()
