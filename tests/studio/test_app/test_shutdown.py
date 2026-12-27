"""Stopping the studio disables every app state, after the sessions, the last library enabled first (#615).

What an app state saves, flushes, closes or stops in ``on_disable`` is done when the studio stops,
not only when its library is disabled or reloaded. A library enabled after another may use that
one's state while it runs (a protocol driver registered with the library that owns the protocol),
so it lets go of it first.

The app is the studio's own (``real_app.haywire_app``), and its shutdown is the handler NiceGUI
runs when the studio stops (``HaywireApp.on_app_shutdown``), called here as NiceGUI calls it. The
workspace's ``barn/`` holds three small libraries, each with one app state that notes its hooks in
a file of the workspace.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from tests.studio.real_app import haywire_app

pytestmark = pytest.mark.integration

_PROBES = ("haybale_shutdown_probe_a", "haybale_shutdown_probe_b", "haybale_shutdown_probe_c")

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

# workspace/barn/<package>/states/probe.py: the workspace is three folders up.
_STATE = """\
from pathlib import Path

from haywire.core.state import AppState
from haywire.core.state.decorator import state

WORKSPACE = Path(__file__).resolve().parents[3]
NAME = "{name}"


def _note(hook: str) -> None:
    with (WORKSPACE / "hooks.txt").open("a") as notes:
        notes.write(f"{{hook}} {{NAME}}\\n")


@state()
class Probe(AppState):
    def on_enable(self) -> None:
        _note("enable")

    def on_disable(self) -> None:
        _note("disable")
        if (WORKSPACE / f"raise-{{NAME}}").exists():
            raise RuntimeError(f"{{NAME}} cannot stop")
"""


@pytest.fixture
def ledger() -> Iterator[ErrorLedger]:
    """A ledger of the test's own, so the entries it reads are the test's."""
    previous = get_error_ledger()
    fresh = ErrorLedger()
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


@pytest.fixture
def workspace(tmp_path: Path) -> Iterator[Path]:
    """A workspace whose ``barn/`` holds the probe libraries; their modules are dropped after."""
    for name in _PROBES:
        package = tmp_path / "barn" / name
        (package / "states").mkdir(parents=True)
        (package / "haybale.toml").write_text(f'name = "{name.replace("_", "-")}"\nversion = "0.0.1"\n')
        (package / "__init__.py").write_text(_LIBRARY)
        (package / "states" / "__init__.py").write_text("")
        (package / "states" / "probe.py").write_text(_STATE.format(name=name))
    try:
        yield tmp_path
    finally:
        # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
        for module in [m for m in list(sys.modules) if m.split(".")[0] in _PROBES]:
            del sys.modules[module]


@pytest.fixture
def app(ledger: ErrorLedger, workspace: Path) -> Iterator[Any]:
    """The studio's app at the workspace, its states enabled as the studio starts them."""
    with haywire_app(workspace) as app:
        yield app


def _hooks(workspace: Path, hook: str) -> list[str]:
    """The probes whose ``hook`` ran, in the order they ran."""
    notes = workspace / "hooks.txt"
    lines = notes.read_text().splitlines() if notes.exists() else []
    return [name for line in lines for kind, name in [line.split()] if kind == hook]


def test_stopping_the_studio_disables_every_app_state_the_last_enabled_first(app, workspace):
    enabled = _hooks(workspace, "enable")
    assert sorted(enabled) == sorted(_PROBES), "the studio enabled every probe's state"

    app.on_app_shutdown()

    assert _hooks(workspace, "disable") == list(reversed(enabled))


def test_a_state_whose_on_disable_raises_is_recorded_and_the_next_still_stops(app, workspace, ledger):
    enabled = _hooks(workspace, "enable")
    failing = enabled[-1]  # the first one disabled, so others come after it
    (workspace / f"raise-{failing}").touch()
    probe = sys.modules[f"{failing}.states.probe"].Probe

    app.on_app_shutdown()

    assert _hooks(workspace, "disable") == list(reversed(enabled))
    (entry,) = ledger.query(registry_key=probe.class_identity.registry_key).entries
    assert entry.operation == "LibraryState.on_disable"


@pytest.mark.parametrize("before", ["a first shutdown", "its library's disable"])
def test_an_app_state_is_disabled_once(app, workspace, before):
    """``on_disable`` releases what ``on_enable`` acquired; a second run would release it twice.

    NiceGUI's shutdown handler and the studio's own cleanup after ``ui.run`` both stop the app.
    A library a user disabled while the studio ran has already disabled its states.
    """
    target = _PROBES[0]
    if before == "a first shutdown":
        app.on_app_shutdown()
    else:
        libraries = app.library_service.get_library_registry()
        (library,) = [
            lib
            for name in libraries.list_names()
            if (lib := libraries.get_library(name)) is not None and type(lib).__module__ == target
        ]
        # The steps of LibraryRegistry.disable_library, which refuses a folder library.
        library.disable()
        app.library_state_container.on_library_disabled(library)
    assert _hooks(workspace, "disable").count(target) == 1

    app.on_app_shutdown()

    assert _hooks(workspace, "disable").count(target) == 1
