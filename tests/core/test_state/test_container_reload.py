"""A hot-reloaded state stays enabled: a later enable callback does not enable it again (#461).

A state module edited on disk reaches the container as CLASS_RELOADED: the old
instance is disabled and the new one enabled at once. ``on_library_enabled`` fires
again for a library that is already enabled (``LibraryRegistry.enable_library`` on
an enabled library, the startup catch-up), and it skips the states it has already
enabled. Before #461 the reload left its key out of that bookkeeping, so the next
callback ran ``on_enable`` a second time on the reloaded instance.

The library, the registry, the container and the reload are real; the edit is
handed to the registry as the file watcher hands it.
"""

from __future__ import annotations

import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from haywire.core.library.base import BaseLibrary
from haywire.core.registry.base import FileChangeEvent, FileEventType
from haywire.core.state import LibraryStateContainer, StateRegistry

_PACKAGE = "haybale_reload_probe"

_TOML = 'name = "haybale-reload-probe"\nversion = "0.0.1"\n'

_LIBRARY = """\
from pathlib import Path

from haywire.core.library.base import BaseLibrary
from haywire.core.library.decorator import library
from haywire.core.state import StateRegistry


@library()
class Library(BaseLibrary):
    def register_components(self):
        self.add_folder_to_registry(str(Path(__file__).parent / "states"), StateRegistry)

    def validate(self) -> bool:
        return True
"""

# Outside the watched folder, so a reload of the state module does not reset it.
_SINK = "CALLS: list[tuple[str, str, str]] = []\n"

_STATES = """\
from haywire.core.state import AppState, SessionState
from haywire.core.state.decorator import state
from haybale_reload_probe.sink import CALLS

VERSION = "{version}"


@state()
class ProbeApp(AppState):
    def on_enable(self) -> None:
        CALLS.append(("app", VERSION, "app"))


@state()
class ProbeSession(SessionState):
    def on_enable(self) -> None:
        CALLS.append(("session", VERSION, self.session_id))
"""


@pytest.fixture
def probe(tmp_path: Path) -> Iterator[tuple[BaseLibrary, StateRegistry, LibraryStateContainer, Path]]:
    """Enable the probe library with one session attached, as the studio does at startup."""
    package_dir = tmp_path / _PACKAGE
    (package_dir / "states").mkdir(parents=True)
    (package_dir / "haybale.toml").write_text(_TOML)
    (package_dir / "__init__.py").write_text(_LIBRARY)
    (package_dir / "sink.py").write_text(_SINK)
    (package_dir / "states" / "__init__.py").write_text("")
    states_file = package_dir / "states" / "probe_states.py"
    states_file.write_text(_STATES.format(version="v1"))

    sys.path.insert(0, str(tmp_path))
    try:
        package = __import__(_PACKAGE)
        registry = StateRegistry()
        container = LibraryStateContainer(registry)
        container.subscribe_to_lifecycle_events()
        container.attach_session("s1")

        library = package.Library(file_path=str(package_dir / "__init__.py"))
        library.add_registry(StateRegistry, registry)
        library.enable()
        container.on_library_enabled(library)
        yield library, registry, container, states_file
    finally:
        sys.path.remove(str(tmp_path))
        # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
        for name in [n for n in list(sys.modules) if n == _PACKAGE or n.startswith(f"{_PACKAGE}.")]:
            del sys.modules[name]


def _calls(scope: str) -> list[tuple[str, str]]:
    sink = sys.modules[f"{_PACKAGE}.sink"]
    return [(version, who) for kind, version, who in sink.CALLS if kind == scope]


def _reload(library: BaseLibrary, registry: StateRegistry, states_file: Path) -> None:
    # A new length, so the bytecode cache (keyed on mtime and size) cannot serve v1.
    states_file.write_text(_STATES.format(version="edited"))
    registry.event_dispatcher(
        FileChangeEvent(
            file_path=str(states_file),
            event_type=FileEventType.MODIFIED,
            library_identity=library.identity,
            timestamp=time.time(),
        )
    )


@pytest.mark.unit
@pytest.mark.core
def test_a_reloaded_app_state_is_not_enabled_again_by_a_later_enable(probe) -> None:
    library, registry, container, states_file = probe

    _reload(library, registry, states_file)
    container.on_library_enabled(library)

    assert _calls("app") == [("v1", "app"), ("edited", "app")]


@pytest.mark.unit
@pytest.mark.core
def test_a_reloaded_session_state_is_not_enabled_again_by_a_later_enable(probe) -> None:
    library, registry, container, states_file = probe

    _reload(library, registry, states_file)
    container.on_library_enabled(library)

    assert _calls("session") == [("v1", "s1"), ("edited", "s1")]
