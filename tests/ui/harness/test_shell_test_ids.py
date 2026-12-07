"""Test ids on what documentation scenes click: rail icons, haystack entries, tabs, panel headers.

The scheme (#379, decided 2026-12-06) is ``data-testid="<kind>:<key>"``, the key being the id
the code already routes by: ``slot-tab:<binding id>`` on a slot's rail icon or tab,
``haystack-entry:<binding id>`` on a Haystack row, ``panel:<panel registry key>`` on a
Properties panel, whose header is the panel's first ``[aria-expanded]``. Asserted on the real
shell, driven by these ids alone, as a scene drives it: no coordinates, no wording.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from haybale_graph_editor.editors.graph_editor import GraphEditor
from haybale_haystack.editors.haystack_editor import HaystackEditor
from haybale_studio.editors.errors_editor import ErrorsEditor
from haybale_studio.panels.properties.setting.app import ThemeSettingsPanel
from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled

pytestmark = pytest.mark.ui


def _tab_id(registry_key: str, binding_id: str | None = None) -> str:
    """The test id of a slot's rail icon or tab: its editor's binding id after ``slot-tab:``."""
    return f"slot-tab:{registry_key}::{binding_id}" if binding_id else f"slot-tab:{registry_key}"


def test_rail_icons_and_tabs_carry_their_binding_id(page: Page, harness):
    """Each slot's bar items carry ``slot-tab:<binding id>``, in the slot that shows them."""
    goto_ready(page, f"{harness}/shell")

    action = page.locator('[data-hw-slot="action"]')
    expect(action.get_by_test_id(_tab_id(HaystackEditor.class_identity.registry_key))).to_be_visible()
    info = page.locator('[data-hw-slot="info"]')
    expect(info.get_by_test_id(_tab_id(ErrorsEditor.class_identity.registry_key))).to_be_visible()


def test_a_scene_opens_a_graph_by_test_ids_alone(page: Page, harness):
    """Rail icon, then Haystack entry, then the graph's tab and its fitted canvas."""
    goto_ready(page, f"{harness}/shell?graph=1")
    graph_id = page.get_by_test_id("shell-graph-id").text_content()
    assert graph_id

    haystack_icon = page.get_by_test_id(_tab_id(HaystackEditor.class_identity.registry_key))
    expect(haystack_icon).to_have_attribute("aria-selected", "false")
    haystack_icon.click()
    expect(haystack_icon).to_have_attribute("aria-selected", "true")

    page.get_by_test_id(f"haystack-entry:{graph_id}").click()

    tab = page.locator('[data-hw-slot="edit"]').get_by_test_id(
        _tab_id(GraphEditor.class_identity.registry_key, graph_id)
    )
    expect(tab).to_have_attribute("aria-selected", "true")
    expect(page.locator(".zoom-pan-container[data-hw-fit-pending]")).to_have_attribute(
        "data-hw-fit-done", "1"
    )
    wait_for_canvas_settled(page)


def test_a_panel_header_is_the_panels_first_aria_expanded(page: Page, harness):
    """A Properties panel carries ``panel:<registry key>``; its header toggles it."""
    goto_ready(page, f"{harness}/shell")

    panel = page.get_by_test_id(f"panel:{ThemeSettingsPanel.class_identity.registry_key}")
    header = panel.locator("[aria-expanded]").first
    expect(header).to_have_attribute("aria-expanded", "true")
    header.click()
    expect(header).to_have_attribute("aria-expanded", "false")
