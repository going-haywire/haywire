"""LibraryInfo carries a Haybale row whether or not the library is installed."""

from __future__ import annotations

from haywire.core.library.haybale import Haybale
from haywire.core.library.install_type import InstallType


def test_entry_for_haybale_builds_a_not_installed_info():
    from haybale_marketplace.library_manager import LibraryManager

    pkg = Haybale(name="haybale-x", version="2.0.0", label="X", source="pypi")
    info = LibraryManager.entry_for_haybale(pkg)
    assert info.installed is False
    assert info.install_type is InstallType.NOT_INSTALLED
    assert info.row is pkg
    assert info.row.name == "haybale-x"
