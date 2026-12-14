"""Fixtures for the state tests that load the real libraries."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from injector import Injector

from haywire.core.di.test_config import create_test_library_system
from haywire.core.library.registry import LibraryRegistry


@pytest.fixture
def loaded_injector() -> Iterator[Injector]:
    """The injector of a fresh library system with every library enabled, unwatched when the test ends.

    Watching is off, but a library that asks for it with ``@library(file_watcher=True)``
    is watched all the same. Left running, such a watcher reloads files that tests in
    other workers rewrite and logs the failures into whatever error ledger is current
    in this one (#530), so the teardown stops every library's watcher.
    """
    service = create_test_library_system(load_libraries=True)
    yield service.injector
    registry = service.injector.get(LibraryRegistry)
    for name in registry.list_names():
        library = registry.get_library(name)
        if library is not None:
            library.file_watcher.stop()
