from __future__ import annotations
from pathlib import Path

from haywire.api.workbench import EditorRegistry, FarmhandRegistry, PanelRegistry, StateRegistry
from haywire.api import BaseLibrary, SettingsRegistry, library


# --8<-- [start:marketplace_library]
@library(
    file_watcher=True,
)
class Library(BaseLibrary):
    """Marketplace library — install/uninstall/enable UI.

    - publishes the LibraryManager for editor consumption
    - marketstall orchestration (parse/refresh/etc.)
    - library browser, overview, component..
    """

    def register_components(self):
        base_path = Path(__file__).parent

        # The order of the scans does not matter: a folder scan imports a module
        # already imported by another folder's module as it is, so editors and
        # farmhands hold the same state classes the registry does
        # (tests/core/test_libraries/test_registries.py).
        self.add_folder_to_registry(
            folder_path=str(base_path / "states"),
            registry_cls=StateRegistry,
        )

        self.add_folder_to_registry(
            folder_path=str(base_path / "settings"),
            registry_cls=SettingsRegistry,
        )

        self.add_folder_to_registry(
            folder_path=str(base_path / "farmhands"),
            registry_cls=FarmhandRegistry,
        )

        self.add_folder_to_registry(
            folder_path=str(base_path / "editors"),
            registry_cls=EditorRegistry,
        )

        self.add_folder_to_registry(
            folder_path=str(base_path / "panels"),
            registry_cls=PanelRegistry,
        )

    def validate(self) -> bool:
        return True


# --8<-- [end:marketplace_library]
