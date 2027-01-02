"""Every shipped editor and panel declares its access deliberately: the default is edit.

The tables below are the tiers each editor and panel is meant to require (ADR 0027, and ADR 0060
for the Properties editor's inspector tabs, which a viewer reads). The studio's real shell then
shows what a principal holding a tier is offered (``real_shell.py``): the tier is the access
provider's answer (the ``tier`` fixture), read live, as ADR 0027 says.
"""

from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui

from haybale_graph_editor.surfaces.edge import EdgeInspector
from haybale_graph_editor.surfaces.graph import GraphInspector
from haybale_graph_editor.surfaces.node import NodeInspector, SettingsInspector
from haybale_graph_editor.surfaces.ports import PortInspector
from haywire.barn.builtin.surfaces import (
    AppSettingsSurface,
    CanvasSettingsSurface,
    DebugSurface,
    ExecutionInspectorSurface,
)
from haywire.core.access import AccessTier, required_tier
from haywire.core.signals import Reveal
from tests.studio.real_shell import binding, shown_panel, tabs_in
from tests.ui.user_wait import eventually

#: Editors a principal below edit may open: each reads, or gates its own actions.
VIEW_EDITORS = {
    "ActivityEditor",
    "AudioDevicesEditor",
    "ComponentDocsEditor",
    "ErrorsEditor",
    "GraphEditor",
    "HaystackEditor",
    "LogEditor",
    "ModelsEditor",
    "PropertiesEditor",
    "QuestionnaireEditor",
    "ShortcutsEditor",
}
#: The editors of the project's code need admin as well (#657): edit changes graphs, not code.
ADMIN_EDITORS = {
    "CodeEditor",
    "ComponentSourceEditor",
    "FileViewerEditor",
    "LazyFileBrowserEditor",
    "RosterEditor",
    "VolumesEditor",
}

#: Panels a principal below edit reaches: the account menu, and the Properties editor's inspector
#: tabs, read-only below edit (ADR 0060).
INSPECTOR_PANELS = {
    "EdgeAdapterChainPanel",
    "EdgeErrorsPanel",
    "EdgePathPanel",
    "EdgePropagationPanel",
    "EdgeStatsPanel",
    "EdgeStylePanel",
    "EdgeWarningsPanel",
    "GraphInfoPanel",
    "GraphMetadataPanel",
    "GraphSettingsPanel",
    "NodeErrorsPanel",
    "NodePreviousSetupPanel",
    "NodeInfoPanel",
    "NodePortsPanel",
    "NodePropertiesPanel",
    "NodeSettingsPanel",
    "NodeStatusPanel",
}
VIEW_PANELS = {
    "DeveloperModePanel",
    "LogoutPanel",
    "OpenActivityPanel",
} | INSPECTOR_PANELS
ADMIN_PANELS = {
    "CloneToLibraryMenuPanel",
    "EdgeAdapterEditMenuPanel",
    "EditEdgeMenuPanel",
    "EditMacroMenuPanel",
    "EditSelectionMenuPanel",
    "GraphFileSectionPanel",
    "NewNodeToolbarPanel",
    "NodeSkinMenuPanel",
    "NodeSourceMenuPanel",
    "NodeThemeMenuPanel",
    "OpenInCodeEditorMenuPanel",
    "OpenInFileViewerMenuPanel",
    "OpenRosterPanel",
    "PinEditMenuPanel",
    "PortTypeMenuPanel",
    "PortWidgetMenuPanel",
    "RotateSecretPanel",
    "SaveNewMacroMenuPanel",
    "SecurityPanel",
    "UpdateMacroMenuPanel",
}


#: Editors and panels at the edit default, listed so that a new one has to be looked at.
EDIT_EDITORS = {
    "HistoryEditor",
    "LibraryBrowserEditor",
    "LibraryOverviewEditor",
    "ShareEditor",
}
EDIT_PANELS = {
    "ActivitySettingsPanel",
    "ModelsSettingsPanel",
    "ImageSettingsPanel",
    "AudioSettingsPanel",
    "HaystackSettingsPanel",
    "MarketplaceSettingsPanel",
    "AddToStageMenuPanel",
    "AppearanceToolbarPanel",
    "ArrangeAllMenuPanel",
    "ArrangeSettingsPanel",
    "ArrangeDownstreamMenuPanel",
    "ArrangeFlowMenuPanel",
    "ArrangeSelectionMenuPanel",
    "ArrangeUpstreamMenuPanel",
    "BringForwardMenuPanel",
    "BringToFrontMenuPanel",
    "CanvasSettingsPanel",
    "ClearDetailOverridesMenuPanel",
    "ClearSettingMenuPanel",
    "CollapseSelectionMenuPanel",
    "CollapseToGroupMenuPanel",
    "CollapseToolbarPanel",
    "CopySelectionMenuPanel",
    "CreateNodeMenuPanel",
    "DebugOverlaySettingsPanel",
    "DebugSettingsPanel",
    "DeleteEdgeMenuPanel",
    "DeleteSelectionMenuPanel",
    "DetachSettingMenuPanel",
    "DetailRankMenuPanel",
    "DetailSelectionMenuPanel",
    "DevelopSelectionMenuPanel",
    "DissolveRerouteMenuPanel",
    "EdgeDefaultSettingsPanel",
    "EdgeErrorsMenuPanel",
    "EdgePropagationMenuPanel",
    "EdgeStyleBodyPanel",
    "EdgeStyleMenuPanel",
    "EdgeStyleToolbarPanel",
    "EdgeWarningsMenuPanel",
    "EditInstanceMenuPanel",
    "EditingSettingsPanel",
    "EditorZoomPanSettingsPanel",
    "EnterMenuPanel",
    "ExecutionSettingsPanel",
    "FocusGraphPanel",
    "GraphContextPanel",
    "GraphMorePanel",
    "GraphRunSettingsPanel",
    "GroupMenuPanel",
    "HidePinMenuPanel",
    "InsertRerouteMenuPanel",
    "LayoutSelectionMenuPanel",
    "RotateClockwiseMenuPanel",
    "RotateCounterClockwiseMenuPanel",
    "LockToolbarPanel",
    "MacroSelectionMenuPanel",
    "MinimapSettingsPanel",
    "ModifiedInstanceMenuPanel",
    "NodeAppearancePanel",
    "NodeErrorsSelectionMenuPanel",
    "NodeSearchPanel",
    "PreviousSetupSelectionMenuPanel",
    "NodeSkinDefaultPanel",
    "NodeSkinSettingsPanel",
    "OpenInHaystackMenuPanel",
    "PastePanel",
    "PinShowWidgetMenuPanel",
    "PortShowWidgetStrategyPanel",
    "RebuildSelectionMenuPanel",
    "ReconnectEdgeMenuPanel",
    "RedrawSelectionMenuPanel",
    "RemoveFromStageMenuPanel",
    "ResetNodeCardsMenuPanel",
    "ResetSelectionMenuPanel",
    "ResetSettingMenuPanel",
    "RevalidateSelectionMenuPanel",
    "SearchNodesToolbarPanel",
    "SelectionOverflowPanel",
    "SendBackwardMenuPanel",
    "SendToBackMenuPanel",
    "TestCopyNodeMenuPanel",
    "TestCopySelectionMenuPanel",
    "TestCreateNodeMenuPanel",
    "TestDeleteEdgeMenuPanel",
    "TestDeleteNodeMenuPanel",
    "TestEdgeErrorsMenuPanel",
    "TestEdgePathMenuPanel",
    "TestEdgeWarningsMenuPanel",
    "TestInspectEdgeMenuPanel",
    "TestPasteSelectionMenuPanel",
    "TestRedrawNodeMenuPanel",
    "TestResetNodeMenuPanel",
    "TestRevalidateNodeMenuPanel",
    "TestSessionStateMenuPanel",
    "ThemeSettingsPanel",
    "TrimCanvasPanel",
    "SelectDownstreamMenuPanel",
    "SelectFlowSelectionMenuPanel",
    "SelectUpstreamMenuPanel",
}


def _expected(name: str, view: set[str], edit: set[str], admin: set[str]) -> AccessTier | None:
    """The tier ``name`` is listed under, or ``None`` if it is in no table."""
    for table, tier in ((view, AccessTier.VIEW), (edit, AccessTier.EDIT), (admin, AccessTier.ADMIN)):
        if name in table:
            return tier
    return None


_REPO = Path(__file__).resolve().parents[2]


def _classes(library_system, registry_cls) -> dict[str, type]:
    """The registered classes from this repo; libraries installed from elsewhere are left out."""
    registry = library_system.injector.get(registry_cls)
    classes = (registry.get(key) for key in registry.list_names())
    return {
        cls.__name__: cls
        for cls in classes
        if cls is not None and Path(inspect.getfile(cls)).resolve().is_relative_to(_REPO)
    }


@pytest.fixture
def editors(library_system) -> dict[str, type]:
    from haywire.ui.editor.registry import EditorRegistry

    return _classes(library_system, EditorRegistry)


@pytest.fixture
def panels(library_system) -> dict[str, type]:
    from haywire.ui.panel.registry import PanelRegistry

    return _classes(library_system, PanelRegistry)


@pytest.mark.integration
def test_every_editor_and_panel_is_classified(editors, panels) -> None:
    """Each registered editor and panel is listed once, at the tier it declares."""
    problems = []
    for found, view, edit, admin in (
        (editors, VIEW_EDITORS, EDIT_EDITORS, ADMIN_EDITORS),
        (panels, VIEW_PANELS, EDIT_PANELS, ADMIN_PANELS),
    ):
        for name, cls in sorted(found.items()):
            expected = _expected(name, view, edit, admin)
            if expected is None:
                problems.append(f"{name}: not classified in this test (declares {required_tier(cls).value})")
            elif required_tier(cls) is not expected:
                problems.append(f"{name}: {required_tier(cls).value}, expected {expected.value}")
    assert not problems, "\n".join(problems)


@pytest.mark.integration
def test_the_tables_name_only_registered_components(editors, panels) -> None:
    assert (VIEW_EDITORS | EDIT_EDITORS | ADMIN_EDITORS) - set(editors) == set()
    assert (VIEW_PANELS | EDIT_PANELS | ADMIN_PANELS) - set(panels) == set()


#: The Properties tabs of the app's own settings: unstamped global settings, edited from edit up.
APP_SETTINGS_TABS = (AppSettingsSurface, ExecutionInspectorSurface, CanvasSettingsSurface, DebugSurface)

#: The graph editor's inspector tabs (ADR 0060).
INSPECTOR_TABS = (GraphInspector, NodeInspector, SettingsInspector, PortInspector, EdgeInspector)


def _icons(surfaces: Any) -> set[str]:
    """The icon each surface's Properties tab is drawn with, as its class declares it."""
    return {surface.presentation.icon for surface in surfaces}


def _panel_keys(library_system: Any, surface: Any) -> set[str]:
    """The registry keys of the panels ``surface``'s tab holds."""
    from haywire.ui.panel.registry import PanelRegistry

    registry = library_system.injector.get(PanelRegistry)
    return {str(panel.class_identity.registry_key) for panel in registry.get_panels(surface)}


def _properties(user: Any) -> Any:
    """The Properties editor as the context slot shows it."""
    from haybale_studio.editors.properties_editor import PropertiesEditor

    panel = shown_panel(user, PropertiesEditor.class_identity.default_slot)
    assert panel is not None
    assert panel.props["data-hw-binding"] == binding(PropertiesEditor)
    return panel


def offered_tabs(user: Any) -> set[str]:
    """The icons of the tabs the Properties editor offers: the buttons beside its content.

    The content is the outermost column the session's mode gates (``data-hw-mode-scope``).
    """
    content = next(
        el for el in _properties(user).descendants() if el.props.get("data-hw-mode-scope") == "session"
    )
    (strip,) = [el for el in content.parent_slot.children if el is not content]
    return {str(el.props["icon"]) for el in strip.default_slot.children if isinstance(el, ui.button)}


def shown_panels(user: Any) -> set[str]:
    """The registry keys of the panels the Properties editor shows, those of its active tab."""
    prefix = "panel:"
    return {
        str(el.props["data-testid"])[len(prefix) :]
        for el in _properties(user).descendants()
        if str(el.props.get("data-testid", "")).startswith(prefix)
    }


def _open_graph(user: Any, studio: Any, haystack: Any) -> None:
    """Open a new graph in the edit slot, as "New graph" does: its graph becomes the active one."""
    from haybale_graph_editor.editors.graph_editor import GraphEditor

    entry = haystack.create_new()
    with user:
        studio.session.publish(Reveal(editor=GraphEditor, binding_id=entry.binding_id))


@pytest.mark.integration
@pytest.mark.anyio
@pytest.mark.parametrize(("tier_held", "shown"), [(AccessTier.VIEW, False), (AccessTier.EDIT, True)])
async def test_a_viewer_is_not_shown_an_edit_editor(
    studio_user, studio, open_shell, tier, editors, tier_held: AccessTier, shown: bool
) -> None:
    """The Share editor publishes the project, so it needs edit; the Properties editor a viewer reads."""
    share = editors["ShareEditor"]
    properties = editors["PropertiesEditor"]
    tier(tier_held)
    await open_shell()

    with studio_user:
        studio.session.publish(Reveal(editor=share))

    assert (binding(share) in tabs_in(studio_user, share.class_identity.default_slot)) is shown
    assert binding(properties) in tabs_in(studio_user, properties.class_identity.default_slot)


@pytest.mark.integration
@pytest.mark.anyio
@pytest.mark.parametrize(("tier_held", "shown"), [(AccessTier.EDIT, False), (AccessTier.ADMIN, True)])
@pytest.mark.parametrize(
    "name", ["LazyFileBrowserEditor", "FileViewerEditor", "CodeEditor", "ComponentSourceEditor"]
)
async def test_the_file_editors_are_shown_from_admin_on(
    studio_user, studio, open_shell, tier, editors, tmp_path, name: str, tier_held: AccessTier, shown: bool
) -> None:
    """The editors of the project's code need admin (#657): edit changes graphs, not code (security.md §9).

    Files and the Component Source editor are in their bars from the shell's first draw; the File
    Viewer and the Code Editor open on a file, as the Files menu's rows reveal them.
    """
    from haywire.ui.editor.identity import OpenBehavior

    editor = editors[name]
    script = tmp_path / "script.py"
    script.write_text("print('hi')\n")
    tier(tier_held)
    await open_shell()

    document = None
    if editor.class_identity.opens is OpenBehavior.ON_PAYLOAD:
        document = str(script)
        with studio_user:
            studio.session.publish(Reveal(editor=editor, binding_id=document, label=script.name))

    assert (binding(editor, document) in tabs_in(studio_user, editor.class_identity.default_slot)) is shown


@pytest.mark.integration
def test_a_viewer_reaches_the_inspector_tabs_panels_and_none_of_the_app_settings(
    library_system, studio, tier
) -> None:
    """Every Properties tab's panel reaches a viewer only if it is an inspector panel."""
    from haywire.ui.panel.registry import PanelRegistry

    tier(AccessTier.VIEW)
    context = studio.session.context
    context.principal = "someone"
    registry = library_system.injector.get(PanelRegistry)
    tabs = [s for s in registry.get_root_surfaces() if s.presentation is not None]

    shown: set[str] = set()
    hidden: set[str] = set()
    for surface in tabs:
        for cls in registry.get_panels(surface):
            (shown if context.can_access(required_tier(cls)) else hidden).add(cls.__name__)

    assert shown == INSPECTOR_PANELS
    assert {"ExecutionSettingsPanel", "CanvasSettingsPanel", "DebugSettingsPanel"} <= hidden


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_viewer_is_offered_the_inspector_tabs_and_not_the_app_settings(
    library_system, studio_user, studio, open_shell, haystack, tier
) -> None:
    """A tab none of whose panels reach the principal is neither listed nor the one shown.

    With a graph open, the tab shown first is the lowest-ordered one that applies
    (``PropertiesEditor._resolve_active_surface``): the graph's.
    """
    tier(AccessTier.VIEW)
    await open_shell()
    _open_graph(studio_user, studio, haystack)

    assert await eventually(lambda: bool(shown_panels(studio_user)))
    assert offered_tabs(studio_user) == _icons(INSPECTOR_TABS)
    assert shown_panels(studio_user) <= _panel_keys(library_system, GraphInspector)


@pytest.mark.integration
@pytest.mark.anyio
async def test_an_editor_is_offered_the_app_settings_tabs_and_shown_the_first(
    library_system, studio_user, studio, open_shell, tier
) -> None:
    tier(AccessTier.EDIT)
    await open_shell()

    assert _icons(APP_SETTINGS_TABS) <= offered_tabs(studio_user)
    assert shown_panels(studio_user)
    assert shown_panels(studio_user) <= _panel_keys(library_system, AppSettingsSurface)


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_shown_tab_that_stops_being_offered_gives_way_to_one_that_is(
    library_system, studio_user, studio, open_shell, haystack, tier
) -> None:
    """A demotion takes effect on the next redraw: here the one a newly opened graph brings."""
    tier(AccessTier.EDIT)
    await open_shell()
    assert shown_panels(studio_user) <= _panel_keys(library_system, AppSettingsSurface)

    tier(AccessTier.VIEW)
    _open_graph(studio_user, studio, haystack)

    assert await eventually(lambda: offered_tabs(studio_user).isdisjoint(_icons(APP_SETTINGS_TABS)))
    assert shown_panels(studio_user)
    assert shown_panels(studio_user) <= _panel_keys(library_system, GraphInspector)
