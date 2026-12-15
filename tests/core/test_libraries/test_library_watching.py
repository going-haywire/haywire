"""Which libraries a library system watches for hot reload (#536).

The library registry decides it: nothing until watching is turned on, never a regular
install, and otherwise every editable and folder library when watching is forced (the
studio) or those that ask with ``@library(file_watcher=True)`` when it is not.
"""

from __future__ import annotations

import site
import sys
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest

from haywire.core.library.base import BaseLibrary
from haywire.core.library.install_type import InstallType
from haywire.core.library.registry import LibraryRegistry

_LIBRARY_INIT = """\
from haywire.core.library.base import BaseLibrary
from haywire.core.library.decorator import library


@library(file_watcher={asks})
class Library(BaseLibrary):
    def register_components(self) -> None:
        pass

    def validate(self) -> bool:
        return True
"""


@pytest.fixture
def module_name() -> Iterator[str]:
    """A module name of the test's own, dropped from ``sys.modules`` when it ends."""
    name = f"haybale_watch_{uuid.uuid4().hex[:8]}"
    yield name
    sys.modules.pop(name, None)


def _write_library(parent: Path, module_name: str, *, asks: bool) -> str:
    """Write a library package named ``module_name`` under ``parent`` and return its name."""
    package = parent / module_name
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(_LIBRARY_INIT.format(asks=asks))
    name = module_name.replace("_", "-")
    (package / "haybale.toml").write_text(f'name = "{name}"\nversion = "0.1.0"\nlabel = "Watch demo"\n')
    return name


@contextmanager
def _enabled(registry: LibraryRegistry, name: str) -> Iterator[BaseLibrary]:
    """Scan, enable the library ``name`` and yield it; disable it afterwards, which stops its watcher."""
    registry.scan_for_libraries()
    library = registry.get_library(name)
    assert library is not None
    registry.enable_library(name)
    try:
        yield library
    finally:
        library.disable()


@pytest.mark.parametrize(
    ("watching", "force", "asks", "watched"),
    [
        pytest.param(False, False, True, False, id="off-a-library-that-asks-is-not-watched"),
        pytest.param(True, True, False, True, id="forced-a-library-that-does-not-ask-is-watched"),
        pytest.param(True, False, True, True, id="on-a-library-that-asks-is-watched"),
        pytest.param(True, False, False, False, id="on-a-library-that-does-not-ask-is-not-watched"),
    ],
)
def test_a_folder_library_is_watched_as_the_registry_decides(
    tmp_path: Path, module_name: str, watching: bool, force: bool, asks: bool, watched: bool
) -> None:
    """The forced case is the studio's path; the off case is every test's and CLI command's."""
    name = _write_library(tmp_path, module_name, asks=asks)
    registry = LibraryRegistry()
    registry.load_pip_packages = False
    registry.add_library_root_path(str(tmp_path))
    if watching:
        registry.enable_file_watching(force=force)

    with _enabled(registry, name) as library:
        assert library.enabled
        assert library.is_watched is watched
        assert library.file_watcher.is_started() is watched


@pytest.mark.integration
def test_a_regular_install_is_never_watched(
    tmp_path: Path, module_name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A regular install sits in ``site-packages``, which changes whenever another package installs.

    #403: such an install was watched when its ``@library(file_watcher=True)`` asked.
    """
    site_packages = tmp_path / "site-packages"
    name = _write_library(site_packages, module_name, asks=True)
    dist_info = site_packages / f"{module_name}-0.1.0.dist-info"
    dist_info.mkdir()
    (dist_info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: 0.1.0\n")
    (dist_info / "entry_points.txt").write_text(
        f"[haywire.libraries]\n{module_name} = {module_name}:Library\n"
    )
    monkeypatch.syspath_prepend(str(site_packages))
    monkeypatch.setattr(site, "getsitepackages", lambda: [str(site_packages)])

    registry = LibraryRegistry()
    registry.enable_file_watching(force=True)

    with _enabled(registry, name) as library:
        assert registry.get_library_install_type(name) is InstallType.REGULAR
        assert library.is_watched is False
        assert library.file_watcher.is_started() is False


@pytest.mark.integration
def test_a_system_built_with_watching_off_watches_no_library(library_system) -> None:
    """Every test and CLI command builds its system this way; a watcher left running there
    reloads files other pytest workers write and logs the failures into this one's error
    ledger (#530).
    """
    libraries = library_system.get_library_registry()
    testing = libraries.get_library("haybale-testing")
    assert testing is not None
    assert testing.enabled
    assert testing.identity.file_watcher

    for name in libraries.list_names():
        library = libraries.get_library(name)
        assert library is not None
        assert library.is_watched is False, name
        assert library.file_watcher.is_started() is False, name
