# haywire/ui/themes/workbench.py
"""``BaseTheme``: the values of the studio's CSS tokens, for the shell, the canvas and node cards."""

from __future__ import annotations

from typing import ClassVar

from haywire.core.library.identity import LibraryIdentity
from haywire.ui.themes.identity import ThemeClassIdentity


class _FieldProxy:
    """Minimal descriptor-like object wrapping a plain Color default value."""

    __slots__ = ("_default", "_attr_name")

    def __init__(self, default: str, attr_name: str = ""):
        self._default = default
        self._attr_name = attr_name


class BaseTheme:
    """Base class of a theme: a set of values for the studio's ``--hw-*`` CSS tokens.

    Each token is a class attribute holding a string, named after the token
    without its prefix: ``node_bg`` sets ``--hw-node-bg``, ``bg_page`` sets
    ``--hw-bg-page``. The design guide lists the tokens. A length carries its unit
    in the value (``"3px"``): the value is pasted into CSS as text.

    A subclass of another theme inherits its values and overrides the ones it sets
    itself. A name that is not a token is ignored, without an error.

    ``@theme(theme_type=...)`` decides where the values apply. A workbench theme
    applies to the whole studio and sets every token but those in
    ``optional_tokens``: one it leaves out keeps the previous theme's value after a
    switch, and has none at startup. A node theme
    applies to node cards and sets only what it changes; the rest comes from the
    workbench theme, or from the node theme chosen for the graph or the studio.

    Example::

        @theme(theme_type="node", label="Ocean Nodes")
        class OceanNodeTheme(BaseTheme):
            node_bg = "#0d2137"
            node_border_color = "#1f4e79"
            node_border_width = "2px"
    """

    class_identity: ClassVar[ThemeClassIdentity]
    class_library: ClassVar[LibraryIdentity]

    optional_tokens: ClassVar[frozenset[str]] = frozenset(
        {
            "--hw-separator",
            "--hw-slot-bar-bg-active",
            "--hw-node-backdrop-blur",
            "--hw-edge-selected-extra",
            "--hw-edge-active-extra",
            "--hw-edge-glow-size",
            "--hw-edge-glow-strength",
            "--hw-menu-row-text",
            "--hw-menu-row-icon",
            "--hw-menu-row-icon-size",
            "--hw-menu-row-hover-bg",
            "--hw-menu-row-font-size",
            "--hw-menu-row-font-weight",
            "--hw-menu-row-text-transform",
        }
    )
    """The tokens, by CSS name, that a workbench theme may leave out; it sets every other token."""

    _fields: ClassVar[dict[str, _FieldProxy]] = {}
    _namespace: ClassVar[str] = ""

    # Maps field_name -> CSS variable name.
    # These names match the --hw-* vars used throughout app_shell.py and other CSS.
    #
    # A field NOT in this map is silently dropped by to_css_vars() — it walks
    # the map, not _fields. That is the cost of the map being explicit, and the
    # reason a mistyped token in a theme subclass produces no var and no error.
    _CSS_TOKEN_MAP: ClassVar[dict[str, str]] = {
        # Backgrounds
        "bg_page": "--hw-bg-page",
        "bg_surface": "--hw-bg-surface",
        "bg_sidebar": "--hw-bg-sidebar",
        "bg_elevated": "--hw-bg-elevated",
        "bg_overlay": "--hw-bg-overlay",
        "bg_input": "--hw-bg-input",
        "bg_hover": "--hw-bg-hover",
        "bg_active": "--hw-bg-active",
        # Borders
        "border": "--hw-border",
        "border_strong": "--hw-border-strong",
        # Divider lines (q-separator). Optional: the CSS falls back to --hw-border.
        "separator": "--hw-separator",
        # Text
        "text_body": "--hw-text-body",
        "text_muted": "--hw-text-muted",
        "text_dim": "--hw-text-dim",
        "text_expansion": "--hw-text-expansion",
        "text_on_accent": "--hw-text-on-accent",
        # Accent
        "accent": "--hw-accent",
        "accent_hover": "--hw-accent-hover",
        "accent_active": "--hw-accent-active",
        # Status
        "danger": "--hw-danger",
        "warning": "--hw-warning",
        "warning_dim": "--hw-warning-dim",
        "success": "--hw-success",
        "info": "--hw-info",
        "positive": "--hw-positive",
        # Node chrome — card surface. A node- or graph-authored theme may
        # override any token in this whole map, this group included. Lengths
        # carry their unit IN the value ("3px", not 3): var() is textual
        # substitution, so `border: 3 solid red` is invalid CSS and fails
        # silently. Same shape as muted_opacity / compact_field_h.
        "node_bg": "--hw-node-bg",
        "node_border_color": "--hw-node-border-color",
        "node_border_width": "--hw-node-border-width",
        "node_border_radius": "--hw-node-border-radius",
        "node_header_bg": "--hw-node-header-bg",
        "node_header_text_color": "--hw-node-header-text-color",
        "node_text_color": "--hw-node-text-color",
        # A backdrop blur is EXPENSIVE and the default is "none" for that
        # reason. It blurs everything behind the card, recomputed per card per
        # frame: on a 200-node graph panned zoomed out, blur(10px) measured
        # 1.90x on framerate (34.68 -> 66.00 fps) and doubled p99 from 25ms to
        # 50ms. Set it only on a theme whose card is actually translucent —
        # behind an opaque node_bg the blur is composited underneath and cannot
        # be seen, so it is pure cost. Takes a full filter value ("blur(10px)"),
        # not a length.
        "node_backdrop_blur": "--hw-node-backdrop-blur",
        # Node chrome — canvas affordances expressing editor state.
        #
        # Consumed by canvas.vue on [data-node-id]. The graph and global tiers
        # (.graph-canvas / :root) sit ABOVE [data-node-id] and reach these
        # normally. The node tier (.ui-node-slot) sits BELOW it — custom
        # properties inherit downward only, so a value set there is accepted
        # and written like any other token but is structurally inert for these
        # three: a node-tier theme cannot restyle its own selection ring, no
        # matter what it sets here. See theme-canon.
        "node_selected": "--hw-node-selected",
        "node_active": "--hw-node-active",
        "node_shadow": "--hw-node-shadow",
        # Edges
        "edge_default": "--hw-edge-default",
        "edge_selected": "--hw-edge-selected",
        "edge_active": "--hw-edge-active",
        # Optional lengths added to the edge width while selected / active;
        # canvas.vue falls back to 1px and 2px when a theme sets none.
        "edge_selected_extra": "--hw-edge-selected-extra",
        "edge_active_extra": "--hw-edge-active-extra",
        # Optional glow around a selected edge: a blur length ("12px") and an
        # opacity in percent ("60%"), both with their unit in the value.
        # canvas.vue falls back to 12px and 60% when a theme sets none.
        "edge_glow_size": "--hw-edge-glow-size",
        "edge_glow_strength": "--hw-edge-glow-strength",
        # Canvas
        "canvas_bg": "--hw-canvas-bg",
        "canvas_grid": "--hw-canvas-grid",
        "ghost_pin": "--hw-ghost-pin",
        "danger_bg": "--hw-danger-bg",
        # TopBar
        "topbar_bg": "--hw-topbar-bg",
        "topbar_text": "--hw-topbar-text",
        # Sidebar
        "sidebar_bg": "--hw-sidebar-bg",
        "sidebar_icon": "--hw-sidebar-icon",
        "sidebar_icon_active": "--hw-sidebar-icon-active",
        # Panel
        "panel_bg": "--hw-panel-bg",
        "panel_text": "--hw-panel-text",
        "panel_header_0_bg": "--hw-panel-header-0-bg",
        "panel_header_1_bg": "--hw-panel-header-1-bg",
        # StatusBar
        "statusbar_bg": "--hw-statusbar-bg",
        "statusbar_text": "--hw-statusbar-text",
        # Console
        "console_bg": "--hw-console-bg",
        "console_text": "--hw-console-text",
        # Popups / drag
        "popup_shadow": "--hw-popup-shadow",
        "drag_over": "--hw-drag-over",
        "drag_ghost": "--hw-drag-ghost",
        # Menu rows (hui.menu_row / hui.submenu_row — one row look for every
        # menu). Each is optional: the .hw-menu-row CSS block falls back to the
        # semantic token beside it (text -> --hw-text-body, icon -> --hw-text-dim,
        # hover -> --hw-bg-hover), so a theme sets these only to give menus a
        # look of their own.
        "menu_row_text": "--hw-menu-row-text",
        "menu_row_icon": "--hw-menu-row-icon",
        "menu_row_icon_size": "--hw-menu-row-icon-size",
        "menu_row_hover_bg": "--hw-menu-row-hover-bg",
        "menu_row_font_size": "--hw-menu-row-font-size",
        "menu_row_font_weight": "--hw-menu-row-font-weight",
        "menu_row_text_transform": "--hw-menu-row-text-transform",
        # The active slot's bars. Optional: the CSS falls back to --hw-bg-elevated.
        "slot_bar_bg_active": "--hw-slot-bar-bg-active",
        # Compact fields
        "compact_gap": "--hw-compact-gap",
        "compact_field_h": "--hw-compact-field-h",
        "compact_row_min_h": "--hw-compact-row-min-h",
    }

    tokens: ClassVar[frozenset[str]] = frozenset(_CSS_TOKEN_MAP.values())
    """Every token, by CSS name, that a theme can set; ``optional_tokens`` is a subset."""

    def __init_subclass__(cls, **kwargs: object) -> None:
        super().__init_subclass__(**kwargs)
        # Fresh dict per class, collected along the MRO: the nearest class that
        # names an attribute decides it, so a subclass overrides its parent.
        cls._fields = {}
        seen: set[str] = set()
        for klass in cls.__mro__:
            for name, val in vars(klass).items():
                if name.startswith("_") or name in seen:
                    continue
                seen.add(name)
                if isinstance(val, str) and not callable(val):
                    cls._fields[name] = _FieldProxy(default=val, attr_name=name)

    def to_css_vars(self) -> dict[str, str]:
        """Return ``{css_variable: value}`` for every token the class or one of its parent themes sets.

        When several classes in the chain set a token, the nearest one wins.

        Example::

            OceanNodeTheme().to_css_vars()["--hw-node-bg"]  # "#0d2137"
        """
        result = {}
        for field_name, css_var in self._CSS_TOKEN_MAP.items():
            proxy = self._fields.get(field_name)
            if proxy is not None:
                result[css_var] = proxy._default
        return result
