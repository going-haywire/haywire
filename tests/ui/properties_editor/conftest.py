"""Fixtures of the Properties editor's tests: a real session, a page, and panels of the test's own.

``user``, ``studio`` and ``anyio_backend`` are the panel folder's (``tests/ui/panel/conftest.py``):
a page under NiceGUI's user simulation, and a real session of the studio rooted at ``tmp_path``.
The Properties editor reads its panels from the app's registry (``library_service``'s
``PanelRegistry``), so a library of the test's own is scanned into that registry
(``on_panels.write_panel_library``) and taken out of it after the file.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest

from haywire.ui.panel import PanelRegistry
from tests.ui.panel.conftest import anyio_backend, studio, user  # noqa: F401
from tests.ui.panel.on_panels import PanelLibrary, drop_panel_libraries, write_panel_library


@contextmanager
def panels_in_the_app(
    library_system: Any, tmp_path_factory: pytest.TempPathFactory, modules: dict[str, str]
) -> Iterator[PanelLibrary]:
    """Scan ``modules`` as a library's panels into the app's panel registry; remove them after.

    The registry is the session library system's, which every Properties editor of the worker
    reads, so the library leaves it as a library's disable takes its panels out
    (``remove_folder``), and its modules are forgotten.
    """
    registry = library_system.injector.get(PanelRegistry)
    with pytest.MonkeyPatch.context() as monkeypatch:
        lib = write_panel_library(tmp_path_factory.mktemp("panels"), monkeypatch, modules, registry)
        try:
            yield lib
        finally:
            registry.remove_folder(str(lib.folder), lib.identity)
            drop_panel_libraries(lib)
