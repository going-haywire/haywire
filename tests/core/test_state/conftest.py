"""Fixtures for the library state tests."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from injector import Injector

from haywire.core.di.test_config import create_test_library_system
from tests.conftest import _restore_ambient_di, _snapshot_ambient_di


@pytest.fixture
def own_library_system_injector() -> Iterator[Injector]:
    """The injector of a library system of the test's own, with its libraries loaded.

    Building it makes it ambient: ``LibrarySystemService.initialize()`` publishes the library
    system, its injector and its factories. The ambient DI context the test started with comes
    back after it, so a later test of the worker reads the session library system, not this one.
    """
    snap = _snapshot_ambient_di()
    yield create_test_library_system(load_libraries=True).injector
    _restore_ambient_di(snap)
