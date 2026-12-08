"""The Properties row marks a promoted field as inlet-driven (data-promoted)."""

from __future__ import annotations

from typing import Any, cast

import pytest
from nicegui import Client, ui
from nicegui import app as _app  # noqa: F401

from haywire.ui.panel.render_utils import render_settings
from tests.ui.panel.render_ctx import make_render_ctx, node_route

pytestmark = pytest.mark.integration


def _noop_page() -> None:  # registration target for a headless Client
    pass


def _walk(element):
    """Depth-first walk over a NiceGUI element tree."""
    yield element
    for child in element.default_slot.children:
        yield from _walk(child)


def _find_field_row(root, attr_name: str):
    """Find the ``ui.row`` element carrying ``data-field="<attr_name>"``."""
    for el in _walk(root):
        props = getattr(el, "_props", {})
        if props.get("data-field") == attr_name:
            return el
    return None


def _row_hint(row) -> str | None:
    """The row-level data-hint prop (promotion hint), or None."""
    return getattr(row, "_props", {}).get("data-hint")


def _find_promoted_label(row):
    """The literal 'promoted' widget-column label on an inlet row, or None."""
    for el in _walk(row):
        if "data-promoted-hint" in getattr(el, "_props", {}):
            return el
    return None


def _menu_item_text(item) -> str:
    """A ``MenuItem`` carries no ``.text`` of its own — it holds an ``ItemSection``
    child (``TextElement``) that does. Headless equivalent of what a browser
    renders as the item's label.
    """
    for child in item.default_slot.children:
        text = getattr(child, "text", None)
        if text is not None:
            return text
    return ""


def _menu_items(row) -> dict[str, Any]:
    """Map of menu-item text -> MenuItem element inside the row's context menu."""
    return {_menu_item_text(el): el for el in _walk(row) if type(el).__name__ == "MenuItem"}


def _reset_enabled(row) -> bool:
    item = _menu_items(row).get("Reset to default") or _menu_items(row).get("Reset to global default")
    return item is not None and item.enabled


def _has_editable_widget(row) -> bool:
    """An editable widget renders inside a ``sf-widget`` div WITHOUT a
    ``data-value`` prop (the read-only label fallback carries ``data-value``).
    """
    for el in _walk(row):
        classes = getattr(el, "_classes", [])
        if "sf-widget" in classes:
            props = getattr(el, "_props", {})
            if "data-value" not in props:
                return True
    return False


def test_promoted_unlinked_inlet_row_is_read_only(make_node_with_setting):
    node = make_node_with_setting(accessor="filter", field="threshold")
    from haywire.core.node.promotion import promote_setting

    promote_setting(node, "filter", "threshold")

    row = _render(node)
    assert row is not None
    assert row._props.get("data-promoted-direction") == "inlet"
    assert _row_hint(row) == "promoted to inlet"
    assert not _has_editable_widget(row), "promoted inlet must render read-only, no editable widget"
    lbl = _find_promoted_label(row)
    assert lbl is not None
    assert lbl.text == "promoted"


def test_promoted_outlet_keeps_reset_when_locally_set(make_node_with_setting):
    """Outlet keeps the setting as source of truth: its menu Reset stays enabled,
    but the • dirty glyph is suppressed for any promotion direction (noise on a
    row the user can't act on the same way as an unpromoted field).
    """
    node = make_node_with_setting(accessor="filter", field="threshold")
    from haywire.core.node.promotion import promote_setting
    from haywire.core.types.enums import PortType

    node.filter.threshold = 0.9
    promote_setting(node, "filter", "threshold", direction=PortType.OUTLET)

    row = _render(node)
    assert row is not None
    assert _reset_enabled(row), "promoted outlet must keep reset actionable"
    assert not _dirty_label(row)


# --------------------------------------------------------------------------
# Reset / dirty chrome (• prefix + menu Reset item) — decision Q1/Q2/Q3.
# Reset is shown when a field is locally-set AND not owned by a promoted
# inlet; hidden otherwise. Applies to plain fields, not just mirror fields.
# The • dirty glyph is narrower still: suppressed whenever the field is
# promoted (any direction) or its effective UiState is not NORMAL.
# --------------------------------------------------------------------------


def _dirty_label(row) -> bool:
    """True if the field's label carries the • dirty glyph."""
    for el in _walk(row):
        text = getattr(el, "text", "") or ""
        if text.startswith("• ") or text.startswith("→• "):
            return True
    return False


def _render(node):
    client = Client(cast(Any, _noop_page), request=None)
    with client:
        anchor = ui.column()
        with anchor:
            render_settings(make_render_ctx(), node.filter, route=node_route(node))
    return _find_field_row(anchor, "threshold")


def _click(button) -> None:
    """Fire a NiceGUI element's registered click handler headlessly."""
    listener_id = next(iter(button._event_listeners))
    button._handle_event({"listener_id": listener_id, "args": {}})


def test_pristine_plain_field_has_reset_disabled(make_node_with_setting):
    """An untouched field lists Reset in its menu but greyed (Q4: transient disables)."""
    node = make_node_with_setting(accessor="filter", field="threshold")
    row = _render(node)
    assert row is not None
    assert "Reset to default" in _menu_items(row)
    assert not _reset_enabled(row)
    assert not _dirty_label(row)


def test_promote_then_demote_leaves_an_untouched_field_pristine(make_node_with_setting):
    from haywire.core.node.promotion import demote_setting, promote_setting

    node = make_node_with_setting(accessor="filter", field="threshold")
    default = node.filter.threshold  # 0.5, untouched

    promote_setting(node, "filter", "threshold")
    pid = type(node.filter).__dict__["threshold"].storage_key
    demote_setting(node, pid)

    assert not node.filter._is_locally_set("threshold")
    assert node.filter.threshold == default
    row = _render(node)
    assert row is not None
    assert not _reset_enabled(row)
    assert not _dirty_label(row)


def test_reset_click_clears_chrome_in_place_without_cell_event(make_node_with_setting):
    """For a locally-set field whose value already equals the default, clicking
    reset fires NO cell event (old == new), so the ONLY thing that clears the
    • / reset item is the handler refreshing its own row. Render once, click
    the reset menu item in place, assert the same elements clear — no re-render.
    """
    node = make_node_with_setting(accessor="filter", field="threshold")

    # Locally set, and back at the default value: the "inert reset" case.
    node.filter.threshold = 0.9
    node.filter.threshold = 0.5
    assert node.filter._is_locally_set("threshold")

    client = Client(cast(Any, _noop_page), request=None)
    with client:
        anchor = ui.column()
        with anchor:
            render_settings(make_render_ctx(), node.filter, route=None)

        row = _find_field_row(anchor, "threshold")
        assert row is not None
        assert _reset_enabled(row)
        assert _dirty_label(row)

        _click(_menu_items(row)["Reset to default"])

        # Same DOM, refreshed in place — no _render() rebuild.
        assert not node.filter._is_locally_set("threshold")
        assert not _reset_enabled(row), "reset click must grey the item in place"
        assert not _dirty_label(row), "reset click must drop the • prefix in place"


# --------------------------------------------------------------------------
# Setting-row context menu (Q1/Q2/Q4/Q5/Q9) — the sole promote surface.
# --------------------------------------------------------------------------


def test_menu_promote_click_promotes_inlet(make_node_with_setting):
    from haywire.core.node.promotion import is_field_promoted

    node = make_node_with_setting(accessor="filter", field="threshold")
    row = _render(node)
    _click(_menu_items(row)["inlet"])

    assert is_field_promoted(node.filter, "threshold")
    pid = type(node.filter).__dict__["threshold"].storage_key
    assert pid in node.ports
    assert node.ports[pid].is_inlet()


def test_menu_demote_click_demotes(make_node_with_setting):
    from haywire.core.node.promotion import is_field_promoted, promote_setting

    node = make_node_with_setting(accessor="filter", field="threshold")
    promote_setting(node, "filter", "threshold")
    row = _render(node)
    _click(_menu_items(row)["Demote"])

    assert not is_field_promoted(node.filter, "threshold")
    pid = type(node.filter).__dict__["threshold"].storage_key
    assert pid not in node.ports


def test_nodeless_bag_menu_has_reset_only(make_node_with_setting):
    """A bag without a node (e.g. GraphRunSettings) structurally hides promotion."""
    node = make_node_with_setting(accessor="filter", field="threshold")
    node.filter._node = None

    row = _render(node)
    assert set(_menu_items(row)) == {"Reset to default"}


def test_disabled_row_greys_reset_but_keeps_promote_active(make_node_with_setting):
    """Chrome-locked, not value-locked — promote stays, reset follows the lock."""
    from haywire.core.settings import UiState

    node = make_node_with_setting(accessor="filter", field="threshold")
    node.filter.threshold = 0.9  # dirty — reset would be enabled if NORMAL
    node.filter._set_ui_state("threshold", UiState.DISABLED)

    row = _render(node)
    items = _menu_items(row)
    assert items["inlet"].enabled
    assert items["outlet"].enabled
    assert not _reset_enabled(row)


def test_promoted_config_row_stays_editable(make_node_with_setting):
    """A CONFIG port has no edge — the setting stays the source of truth, so the
    panel row keeps its editable widget (same as an OUTLET). Promoting to config
    ADDS the port's own live widget on the node; it does not move the panel's.
    """
    node = make_node_with_setting(accessor="filter", field="threshold")
    from haywire.core.node.promotion import promote_setting
    from haywire.core.types.enums import PortType

    promote_setting(node, "filter", "threshold", direction=PortType.CONFIG)

    row = _render(node)
    assert row is not None
    assert row._props.get("data-promoted-direction") == "config"
    assert _row_hint(row) == "promoted to config"
    assert _has_editable_widget(row), "promoted config must keep its editable widget"
    assert _find_promoted_label(row) is None
