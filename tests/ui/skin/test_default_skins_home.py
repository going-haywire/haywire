"""The default skins, their settings and the Skin panel ship in haybale-graph-editor (ADR 0057).

ADR 0057 moved the default skins (Stacked, Split, Error), ``NodeSkinSettings`` (namespace
``ui.node.skin`` unchanged, so a user's stored geometry still applies) and the Skin panel from
haybale-studio to haybale-graph-editor, which gains no dependency on the studio. A node that
still names an old ``haybale-studio:skin:*`` key draws the error card.

The skins read their settings bag, so a library's settings are scanned before its skins
(``BaseLibrary._attach_to_registries``, the canonical scan order). The order shows when a
library is disabled and enabled again, as the Library Overview does: each folder is scanned
anew, and a skin folder scanned first redraws the open cards before their settings exist. A
library of the test's own, a settings class and a skin that reads it, is written under
``tmp_path`` and reloaded so, with one of its nodes' cards open.

Cards are drawn as the canvas draws them (``on_card.py``).
"""

from __future__ import annotations

import importlib
import re
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from haybale_graph_editor.settings.node_skin_settings import NodeSkinSettings
from haywire.barn.builtin.surfaces import CanvasSettingsSurface
from haywire.core.settings.registry import SettingsRegistry
from haywire.ui.panel.registry import PanelRegistry
from haywire.ui.skin.registry import SkinRegistry
from tests.conftest import make_node

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

GE = "haybale-graph-editor"
_GE_ROOT = Path(__file__).resolve().parents[3] / "barn/haybale-graph-editor"


def test_the_default_and_error_skins_live_in_graph_editor(library_system) -> None:
    registry = library_system.injector.get(SkinRegistry)
    assert registry.get_default_skin_registry_key() == f"{GE}:skin:StackedNodeSkin"
    assert registry.get_error_skin_registry_key() == f"{GE}:skin:ErrorNodeSkin"
    assert registry.has(f"{GE}:skin:SplitNodeSkin")
    assert not [key for key in registry.list_names() if key.startswith("haybale-studio:skin:")]


def test_a_stored_node_skin_setting_still_applies(library_system) -> None:
    """A user's ``ui.node.skin.pin_gutter``, stored before the move, is the skins' value."""
    registry = library_system.get_settings_registry()
    registry.set_global("ui.node.skin.pin_gutter", 31)
    try:
        assert NodeSkinSettings().pin_gutter == 31
    finally:
        registry.reset_global("ui.node.skin.pin_gutter")


def test_the_skin_settings_panel_lives_in_graph_editor(library_system) -> None:
    panels = library_system.injector.get(PanelRegistry)
    assert panels.has(f"{GE}:panel:NodeSkinSettingsPanel")
    assert not panels.has("haybale-studio:panel:NodeSkinSettingsPanel")
    identity = panels.get(f"{GE}:panel:NodeSkinSettingsPanel").class_identity
    assert identity.surface.id == CanvasSettingsSurface.id
    assert identity.order == 20


def test_graph_editor_never_imports_haybale_studio() -> None:
    """A scan of the library's modules for an import (CS-V2): the dependency is one-way."""
    offenders = [
        path
        for path in (_GE_ROOT / "haybale_graph_editor").rglob("*.py")
        if re.search(r"\bhaybale_studio\b", path.read_text())
    ]
    assert offenders == []
    assert "haybale-studio" not in (_GE_ROOT / "pyproject.toml").read_text()


async def test_an_old_studio_skin_key_draws_the_error_card(cards, graph) -> None:
    from haybale_testing.nodes.testbed.display_probe import DisplayProbeNode

    wrapper = make_node(graph, DisplayProbeNode.class_identity.registry_key)
    wrapper.node.props.skin = "haybale-studio:skin:StackedNodeSkin"

    card = await cards.draw(wrapper)

    assert "error-node-card" in card.frame().classes


# =============================================================================
# Settings before skins: a library disabled and enabled again
# =============================================================================

# The skins folder is declared first: the scan order is the framework's, not the declaration's.
_INIT = """\
from pathlib import Path

from haywire.api import BaseLibrary, SettingsRegistry, SkinRegistry, library


@library()
class Library(BaseLibrary):
    def register_components(self):
        base = Path(__file__).parent
        self.add_folder_to_registry(str(base / "skins"), SkinRegistry)
        self.add_folder_to_registry(str(base / "settings"), SettingsRegistry)

    def validate(self):
        return True
"""

_SETTINGS = """\
from haywire.api import INT, LibrarySettings, setting, settings


@settings(namespace="{namespace}", label="Probe")
class ProbeSettings(LibrarySettings):
    size = setting[INT](3, label="Size")
"""

_SKIN = """\
from nicegui import ui

from haywire.api import BaseSkin, skin
from {package}.settings.probe_settings import ProbeSettings


@skin(label="Probe")
class ProbeSkin(BaseSkin):
    def __init__(self, widget_factory):
        super().__init__(widget_factory)
        self.settings = ProbeSettings()

    def render(self, main_card, wrapper, *, on_stage):
        with main_card.classes("node-card drag-handle zoom-pan-lod0"):
            ui.label(f"size={{self.settings.size}}")
"""


@pytest.fixture
def probe_library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, library_system: Any) -> Iterator[Any]:
    """A library with a settings class and a skin that reads it, enabled in the studio's registries.

    Built as ``LibraryRegistry`` builds a folder library: its ``Library`` class, given the
    studio's registries, then enabled. Disabled and forgotten after the test.
    """
    package = f"haybale_scanorder_{uuid.uuid4().hex[:12]}"
    root = tmp_path / package
    (root / "settings").mkdir(parents=True)
    (root / "skins").mkdir()
    (root / "haybale.toml").write_text(f'name = "{package}"\nversion = "0.0.1"\nlabel = "{package}"\n')
    (root / "__init__.py").write_text(_INIT)
    (root / "settings" / "__init__.py").write_text("")
    (root / "skins" / "__init__.py").write_text("")
    (root / "settings" / "probe_settings.py").write_text(_SETTINGS.format(namespace=f"{package}.probe"))
    (root / "skins" / "probe_skin.py").write_text(_SKIN.format(package=package))
    monkeypatch.syspath_prepend(str(tmp_path))

    module = importlib.import_module(package)
    library = module.Library(str(root / "__init__.py"))
    for registry_cls in (SettingsRegistry, SkinRegistry):
        library.add_registry(registry_cls, library_system.injector.get(registry_cls))
    library.enable()
    try:
        yield library
    finally:
        library.disable()
        # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
        for name in [m for m in list(sys.modules) if m == package or m.startswith(f"{package}.")]:
            del sys.modules[name]


async def test_a_library_enabled_again_redraws_its_open_cards_with_their_settings(
    cards, graph, probe_library
):
    """Disable and Enable rescan every folder: the skins, scanned first, would redraw the open
    cards before the settings they read are defined, and leave them on the error card.
    """
    wrapper = make_node(graph, "haybale-testing:node:AddFloatProbeNode")
    wrapper.node.props.skin = f"{probe_library.identity.name}:skin:ProbeSkin"
    card = await cards.draw(wrapper)
    assert card.labels() == ["size=3"], "the card was not drawn with the library's skin"

    probe_library.disable()
    assert "error-node-card" in card.frame().classes, "a disabled library's skin still draws"
    probe_library.enable()

    assert "error-node-card" not in card.frame().classes
    assert card.labels() == ["size=3"]
