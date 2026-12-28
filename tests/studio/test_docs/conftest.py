from __future__ import annotations

from collections.abc import Iterator

import pytest

from haywire.core.di.context import set_workspace_root
from tests.conftest import _restore_ambient_di, _snapshot_ambient_di


@pytest.fixture(scope="module", autouse=True)
def _ambient_di_put_back(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Put the ambient DI context back after each module of these tests.

    A library system built here (``create_library_system_service``, which ``generate_docs``
    calls too) makes its own factories ambient. A later test in the same worker would then
    build its nodes with them and look its macros up in a registry its fixtures never touched.
    The workspace root is a folder of the module's own meanwhile, as the states that read it in
    ``on_enable`` need one (#742).
    """
    snap = _snapshot_ambient_di()
    set_workspace_root(tmp_path_factory.mktemp("workspace"))
    yield
    _restore_ambient_di(snap)
