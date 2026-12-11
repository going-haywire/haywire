from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.conftest import _restore_ambient_di, _snapshot_ambient_di


@pytest.fixture(scope="module", autouse=True)
def _ambient_di_put_back() -> Iterator[None]:
    """Put the ambient DI context back after each module of these tests.

    A library system built here (``create_library_system_service``, which ``generate_docs``
    calls too) makes its own factories ambient. A later test in the same worker would then
    build its nodes with them and look its macros up in a registry its fixtures never touched.
    """
    snap = _snapshot_ambient_di()
    yield
    _restore_ambient_di(snap)
