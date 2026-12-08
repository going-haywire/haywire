"""LibraryRegistry.disable_library() refuses FOLDER-mechanism libraries.

The one guard core can compute without workspace context, a known and
accepted asymmetry. project_local protection stays
UI-layer-only; this guard covers FOLDER only (today: builtin).
"""

from __future__ import annotations

from unittest.mock import MagicMock

from haywire.core.library.install_type import InstallType
from haywire.core.library.registry import LibraryRegistry


def make_library_mock(library_id: str = "builtin") -> MagicMock:
    lib = MagicMock()
    lib.identity.name = library_id
    lib.identity.label = library_id.capitalize()
    return lib


def register_with_install_type(
    reg: LibraryRegistry, library_id: str, install_type: InstallType
) -> MagicMock:
    lib = make_library_mock(library_id)
    reg._libraries[library_id] = lib
    reg._library_install_types[library_id] = install_type
    return lib


class TestDisableLibraryFolderGuard:
    def test_folder_library_cannot_be_disabled(self):
        reg = LibraryRegistry()
        lib = register_with_install_type(reg, "builtin", InstallType.FOLDER)

        result = reg.disable_library("builtin")

        assert result is False
        lib.disable.assert_not_called()

    def test_editable_library_can_still_be_disabled(self):
        # The guard is FOLDER-only — must not regress EDITABLE/REGULAR.
        reg = LibraryRegistry()
        lib = register_with_install_type(reg, "haybale-foo", InstallType.EDITABLE)

        result = reg.disable_library("haybale-foo")

        assert result is True
        lib.disable.assert_called_once()
