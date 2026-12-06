"""Test Library B for Haywire

Minimal test library to demonstrate multi-library support and for testing purposes.
Contains folders for nodes, widgets, adapters, renderers, and custom types.
"""

from __future__ import annotations

from pathlib import Path
from haywire.api import (
    AdapterRegistry,
    BaseLibrary,
    NodeRegistry,
    SettingsRegistry,
    SkinRegistry,
    ThemeRegistry,
    TypeRegistry,
    WidgetRegistry,
    library,
)
from haywire.api.workbench import FarmhandRegistry, PanelRegistry, StateRegistry


# --8<-- [start:testing_library]
@library(
    file_watcher=True,
)
class Library(BaseLibrary):
    """Test library implementation"""

    def register_components(self):
        """Register all test components with the global registries"""
        """Register nodes and types"""
        base_path = Path(__file__).parent

        # Register types
        self.add_folder_to_registry(folder_path=str(base_path / "types"), registry_cls=TypeRegistry)

        # Register adapters
        self.add_folder_to_registry(folder_path=str(base_path / "adapters"), registry_cls=AdapterRegistry)

        # Register themes
        self.add_folder_to_registry(folder_path=str(base_path / "themes"), registry_cls=ThemeRegistry)

        # Register widgets
        self.add_folder_to_registry(folder_path=str(base_path / "widgets"), registry_cls=WidgetRegistry)

        # Register skins (node skins)
        self.add_folder_to_registry(folder_path=str(base_path / "skins"), registry_cls=SkinRegistry)

        # Register settings
        self.add_folder_to_registry(
            folder_path=str(base_path / "settings"),
            registry_cls=SettingsRegistry,
        )

        # Register nodes
        self.add_folder_to_registry(folder_path=str(base_path / "nodes"), registry_cls=NodeRegistry)

        # Register panels
        self.add_folder_to_registry(folder_path=str(base_path / "panels"), registry_cls=PanelRegistry)

        # Register states LAST — deliberately adversarial ordering. Panels
        # registered above eagerly import TestSessionState, so by the time
        # states/ is scanned the module is already in sys.modules. This is
        # the placement that broke pre-fix: BaseRegistry._on_creation used
        # to force-reload the module, producing a second class object and
        # leaving the panel's reference stale. The fix makes class
        # identity stable regardless of scan order. See
        # tests/core/test_libraries/test_registries.py.
        self.add_folder_to_registry(
            folder_path=str(base_path / "states"),
            registry_cls=StateRegistry,
        )

        # Register MCP tools (canonical order: after state — tools may reference states)
        self.add_folder_to_registry(
            folder_path=str(base_path / "farmhands"),
            registry_cls=FarmhandRegistry,
        )

    def validate(self) -> bool:
        """Validate that the test library is properly structured"""
        return True


# --8<-- [end:testing_library]


# Export for entry point discovery
__all__ = ["Library"]
