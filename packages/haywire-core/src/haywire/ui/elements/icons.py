"""haywire.ui.elements.icons — Semantic icon registry for Haywire UI.

Usage via the hui module-level alias:

    from haywire.ui import elements as hui

    icon=hui.icon.canvas
    icon=hui.icon.add
"""

from __future__ import annotations

from typing import Final


class AppIcon:
    """Semantic icon names for Haywire UI concepts.

    Each Material icon string appears at most once — one icon, one concept.
    Use via the module-level alias:  hui.icon.canvas, hui.icon.edge, etc.

    Raw Material icon reference: https://fonts.google.com/icons?icon.set=Material%20Icons
    """

    # ── Scope tabs (Properties sidebar) ──────────────────────────────────────
    app: Final[str] = "home"
    """Application-wide settings scope."""
    barns: Final[str] = "house_siding"
    """Library-wide settings scope (the Barns tab)."""
    execution: Final[str] = "rocket_launch"
    """Execution behaviour scope."""
    canvas: Final[str] = "view_compact_alt"
    """Canvas & nodes scope."""

    # ── Graph ────────────────────────────────────────────────────────────────
    haystack: Final[str] = "play_arrow"
    """Multi-graph file browser."""

    # ── Volumes ──────────────────────────────────────────────────────────────
    volumes: Final[str] = "storage"
    """Volumes editor: where each named root lives on this machine."""

    # ── Library  ───────────────────────────────────────────────────────────
    library: Final[str] = "storefront"
    """Library icon."""
    registry_key: Final[str] = "key"
    """Registry key or identifier."""
    module: Final[str] = "webhook"
    """Module reference."""

    # ── Console / terminal ────────────────────────────────────────────────────
    terminal: Final[str] = "terminal"
    """Console or script output panel."""

    # ── Network / MCP ─────────────────────────────────────────────────────────
    network: Final[str] = "lan"
    """Studio network binding / MCP server settings."""

    # ── Properties ─────────────────────────────────────────────────
    properties: Final[str] = "settings"

    # -- Core Classes ───────────────────────────────────────────────────────────────
    graph: Final[str] = "account_tree"
    """Graph main icon."""
    subgraph: Final[str] = "workspaces"
    """A Group — one graph standing inside another. Distinct from ``graph``:
    a level bar shows both at once, and the same icon on each would say they
    are the same kind of thing."""
    macro: Final[str] = "extension"
    """A macro — a Subgraph that lives in its own file. Distinct from ``subgraph``:
    a level bar shows both at once."""
    notice: Final[str] = "error_outline"
    """A graph notice — a message a library attaches to an open graph."""
    models: Final[str] = "model_training"
    """Machine-learning models."""
    catalog: Final[str] = "menu_book"
    """A catalog entry — a library's JSON description of a downloadable resource."""
    node: Final[str] = "memory"
    """Node main icon."""
    edge: Final[str] = "cable"
    """Edge main icon."""
    widget: Final[str] = "widgets"
    """Widget main icon."""
    skin: Final[str] = "preview"
    """Skins main icon."""
    adapter: Final[str] = "electrical_services"
    """Adapters main icon."""
    type: Final[str] = "category"
    """Types main icon."""
    panel: Final[str] = "dashboard_customize"
    """Panels main icon."""
    editor: Final[str] = "space_dashboard"
    """Editors main icon."""
    theme: Final[str] = "style"
    """Theme and appearance main icon."""
    state: Final[str] = "data_object"
    """Library state main icon."""
    farmhand: Final[str] = "agriculture"
    """Farmhand (MCP tool) main icon."""

    # ── Canvas sub-panels ────────────────────────────────────────────────────
    canvas_grid: Final[str] = "grid_on"
    """Grid display settings panel."""
    canvas_node_skins: Final[str] = "format_shapes"
    """Node dimensions and typography panel."""
    canvas_zoom_pan: Final[str] = "settings_overscan"
    """Pan and zoom behaviour panel."""
    canvas_minimap: Final[str] = "map"
    """Minimap visibility and position panel."""

    # ── Graph panel sections ──────────────────────────────────────────────────
    graph_info: Final[str] = "info"
    """Graph settings scope (only available when graph has setting bags)."""
    graph_properties: Final[str] = "tune"
    """Graph settings scope (only available when graph has setting bags)."""
    graph_metadata: Final[str] = "fingerprint"
    """Graph settings scope (only available when graph has setting bags)."""

    # ── Node panel sections ──────────────────────────────────────────────────
    node_info: Final[str] = "info"
    """Node identity and metadata panel."""
    node_ports: Final[str] = "commit"
    """Node port list panel."""
    node_status: Final[str] = "check_circle"
    """Node validation and runtime status panel."""
    node_settings: Final[str] = "handyman"
    """Node settings scope (only available when node has setting bags)."""
    node_properties: Final[str] = "tune"
    """Node settings scope (only available when node has setting bags)."""

    # ── Library / editor tabs ────────────────────────────────────────────────
    library_component: Final[str] = "description"
    """Component detail editor."""
    library_docs: Final[str] = "menu_book"
    """Component documentation tab."""
    library_source: Final[str] = "code"
    """Component source tab."""
    library_view: Final[str] = "visibility"
    """Component preview tab."""
    node_source: Final[str] = "code"
    """Node source editor (source of the currently selected graph node)."""
    node_new: Final[str] = "note_add"
    """New Node wizard: write a new node class into a library."""
    node_clone: Final[str] = "file_copy"
    """Clone a node's class into a library, through the New Node wizard."""
    node_search: Final[str] = "manage_search"
    """Node search: find a node by name and create it on the canvas."""
    keyboard: Final[str] = "keyboard"
    """Keyboard shortcuts editor."""

    # ── Edge panels ───────────────────────────────────────────────────────────
    edge_statistics: Final[str] = "line_axis"
    """Edge execution statistics and connection path panels."""
    edge_propagation: Final[str] = "keyboard_double_arrow_right"
    """Edge propagation settings panel."""
    edge_lazy: Final[str] = "beach_access"
    """Lazy (pull-on-demand) edge propagation. The action, not the state — pairs
    with ``edge_eager``, whichever of the two the row would switch to next."""
    edge_eager: Final[str] = "bolt"
    """Eager (push-on-write) edge propagation. Paired with ``edge_lazy``; see that entry."""

    # ── General actions and states ─────────────────────────────────────────────────
    debug: Final[str] = "bug_report"
    """Debug / dev tools scope."""
    checked: Final[str] = "check_box"
    """A togglable menu entry that is currently ON. Paired with ``unchecked``:
    a menu row has no checked state of its own, so the icon carries it."""
    unchecked: Final[str] = "check_box_outline_blank"
    """A togglable menu entry that is currently OFF. See ``checked``."""
    radio_checked: Final[str] = "radio_button_checked"
    """The SELECTED entry of a mutually-exclusive menu group. Paired with
    ``radio_unchecked``. Distinct from ``checked``/``unchecked``, which are
    checkboxes: use those where entries toggle independently, these where
    picking one entry deselects the others (the icon is the only thing saying
    which it is, so the wrong pair misstates how the menu behaves)."""
    radio_unchecked: Final[str] = "radio_button_unchecked"
    """A non-selected entry of a mutually-exclusive menu group. See
    ``radio_checked``."""

    # ── File system ───────────────────────────────────────────────────────────
    folder: Final[str] = "folder"
    """Closed folder / file browser editor."""
    folder_open: Final[str] = "folder_open"
    """Open folder / file selected state."""

    # ── Dialog navigation ────────────────────────────────────────────────────
    back: Final[str] = "arrow_back"
    """Return to the previous page of a multi-step dialog or wizard."""
    go_into: Final[str] = "arrow_forward_ios"
    """The right end of a dialog row that opens a further page when clicked.
    Distinct from ``fold_closed``, which unfolds content in place, and from
    ``arrow_forward``, which marks a step in a traceback or breadcrumb."""

    # ── UI chrome ────────────────────────────────────────────────────────────
    pause: Final[str] = "pause"
    """Pause icon."""
    resume: Final[str] = "play_arrow"
    """Resume icon."""
    execution_start: Final[str] = "play_circle_outline"
    """Play icon inside a circle"""
    execution_stop: Final[str] = "stop_circle"
    """Stop icon inside a circle"""
    download: Final[str] = "download"
    """Download icon."""
    update: Final[str] = "arrow_upward"
    """A newer version is available; as a button, installs it."""
    filter: Final[str] = "filter_alt"
    """Filter icon: shows or hides a list's filters."""
    find_replace: Final[str] = "find_replace"
    """Find and replace icon."""
    aside: Final[str] = "view_sidebar"
    """Top-bar toggle that opens and closes the ASIDE slot."""
    questionnaire: Final[str] = "fact_check"
    """A Questionnaire an agent posted for the user to answer."""
    locked: Final[str] = "lock"
    """Locked / read-only state."""
    unlocked: Final[str] = "lock_open"
    """Unlocked / editable state."""
    close: Final[str] = "close"
    """Dismiss / close a panel or popup."""
    dropdown: Final[str] = "arrow_drop_down"
    """Dropdown chevron / expand menu."""
    expand_full: Final[str] = "open_in_full"
    """Expand to full / modal view."""
    node_collapse: Final[str] = "unfold_less"
    """Fold a node card down to its header (ADR 0032). The action, not the state."""
    node_expand: Final[str] = "unfold_more"
    """Unfold a folded node card. Paired with ``node_collapse``: a toggle shows
    whichever of the two it would DO next, so the icon reads as the verb the
    row's label already says, never as a state indicator contradicting it."""
    stage_add: Final[str] = "playlist_add"
    """Put the selected nodes on the stage."""
    stage_remove: Final[str] = "playlist_remove"
    """Take the selected nodes off the stage; they stay in the patch."""
    arrange: Final[str] = "layers"
    """The stacking-order verbs of the selection menu (the Arrange submenu)."""
    bring_to_front: Final[str] = "flip_to_front"
    """Paint the selected nodes above every other node in this view."""
    bring_forward: Final[str] = "arrow_upward"
    """Move the selected nodes one step up the stacking order."""
    send_backward: Final[str] = "arrow_downward"
    """Move the selected nodes one step down the stacking order."""
    send_to_back: Final[str] = "flip_to_back"
    """Paint the selected nodes below every other node in this view."""
    layout: Final[str] = "schema"
    """The auto-layout verbs of the selection menu (the Layout submenu)."""
    arrange_flow: Final[str] = "hub"
    """Lay out every node connected to the node."""
    arrange_downstream: Final[str] = "east"
    """Lay out the nodes downstream of the node."""
    arrange_upstream: Final[str] = "west"
    """Lay out the nodes upstream of the node."""
    arrange_all: Final[str] = "auto_awesome_mosaic"
    """Lay out the whole graph."""
    rotate_clockwise: Final[str] = "rotate_right"
    """Turn the layout of the selected nodes a quarter turn clockwise."""
    rotate_counter_clockwise: Final[str] = "rotate_left"
    """Turn the layout of the selected nodes a quarter turn counter-clockwise."""
    select_flow: Final[str] = "highlight_alt"
    """The flow-selection verbs of the selection menu (the Select submenu)."""
    select_downstream: Final[str] = "keyboard_double_arrow_right"
    """Select the nodes downstream of the node."""
    select_upstream: Final[str] = "keyboard_double_arrow_left"
    """Select the nodes upstream of the node."""
    node_detail: Final[str] = "tune"
    """Node density rank (NodeDetail) — the Detail submenu and its rows."""
    fold_open: Final[str] = "expand_more"
    """A fold that is open, on a node card or in the Ports panel.

    Unlike ``node_collapse``/``node_expand``, the fold pair shows the STATE, not
    the verb: a disclosure triangle points down when open and right when closed,
    which is what every platform's triangle means. Nothing labels it, so there
    is no verb for it to agree with."""
    fold_closed: Final[str] = "chevron_right"
    """A fold that is closed. Paired with ``fold_open``; see that entry."""
    open_external: Final[str] = "open_in_new"
    """Open in external editor or browser."""
    drag_handle: Final[str] = "drag_indicator"
    """The grip a row is dragged by to reorder it, such as a port in the Ports
    panel. It is the only draggable part of its row, so a row carrying a widget
    stays editable."""

    # ── Data types (haybale) ──────────────────────────────────────────────────
    database: Final[str] = "database"
    """Database / tabular data type."""
    list: Final[str] = "list"
    """List / sequence data type."""

    # ── Actions ──────────────────────────────────────────────────────────────
    add: Final[str] = "add"
    """Add / create action."""
    delete: Final[str] = "delete"
    """Remove / destroy action."""
    copy: Final[str] = "content_copy"
    """Duplicate / copy to clipboard action."""
    clear: Final[str] = "delete_sweep"
    """Wipe a log/list view action (distinct from `delete`, which destroys a single item)."""
    paste: Final[str] = "content_paste"
    """Paste action."""
    refresh: Final[str] = "refresh"
    """Reload / revalidate action."""
    undo: Final[str] = "undo"
    """Return a value to a previous state (distinct from `refresh`, which
    re-reads rather than reverting) — e.g. resetting a setting to its default."""
    history: Final[str] = "history"
    """An undo history: the steps a document can undo and redo."""
    save: Final[str] = "save"
    """Persist to disk action."""
    edit: Final[str] = "edit"
    """Open for editing action."""
    view: Final[str] = "visibility"
    """Open read-only: show an item's details without the controls to change it."""
    shown: Final[str] = "visibility"
    """An item shown on its card; clicking hides it (e.g. a port's row)."""
    hidden: Final[str] = "visibility_off"
    """An item hidden from its card; clicking shows it again, or hides an item."""
    edit_document: Final[str] = "edit_note"
    """Open a document for editing (distinct from `edit`'s bare pencil)."""
    reset: Final[str] = "restart_alt"
    """Reset to default / restart action."""
    promote: Final[str] = "cloud_upload"
    """Promote setting to port"""
    focus_graph: Final[str] = "center_focus_strong"
    """Fit the viewport to show every node in the graph."""
    trim_canvas: Final[str] = "crop"
    """Centre every node on a canvas trimmed to them."""

    # ── Status ───────────────────────────────────────────────────────────────
    ok: Final[str] = "task_alt"
    """Generic success / pass state."""
    error: Final[str] = "error"
    """Error state."""
    warning: Final[str] = "warning"
    """Warning state."""
    suggestion: Final[str] = "lightbulb"
    """Suggestion or hint."""
    traceback: Final[str] = "search"
    """Traceback / stack trace inspection."""
    arrow_forward: Final[str] = "arrow_right"
    """Forward navigation indicator (traceback frames, breadcrumbs)."""
    operation: Final[str] = "build"
    """Operation or build step."""
    message: Final[str] = "message"
    """Generic message or log entry."""
    severity: Final[str] = "shield"
    """Severity level indicator."""
    context: Final[str] = "code"
    """Code or context type indicator."""
    label: Final[str] = "label"
    """Label or tag identifier."""
    line_number: Final[str] = "tag"
    """Line number or numeric reference."""
    palette: Final[str] = "palette"
    """Color indicator."""

    # ── Empty states ─────────────────────────────────────────────────────────
    empty_no_results: Final[str] = "search_off"
    """Empty state: no search results found."""
    empty_binary: Final[str] = "block"
    """Empty state: binary or unreadable file."""
    empty_no_selection: Final[str] = "select_all"
    """Empty state: nothing selected."""
