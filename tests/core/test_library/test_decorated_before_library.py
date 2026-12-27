"""``@library`` refuses a package whose components were decorated before its ``Library`` class.

The promise is the library system's (``docs/architecture/library-system/library-system-arch.md``,
*Invariants*): a component decorated before its ``Library`` class is refused with an
``ImportError``, wherever the library's package lives. Each test runs once for a top-level
package and once for a package inside ``haywire``, where a class in no library falls back to
the builtin key instead of ``__system__`` (#460).
"""

from __future__ import annotations

import importlib
import re
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

import haywire

_NAME = "haybale_early_probe"

_TOML = 'name = "haybale-early-probe"\nversion = "0.0.1"\n'

_STATE = """\
from haywire.core.state import AppState
from haywire.core.state.decorator import state


@state()
class ProbeState(AppState):
    pass
"""

_LIBRARY = """\
from haywire.core.library.base import BaseLibrary
from haywire.core.library.decorator import library


@library()
class Library(BaseLibrary):
    def register_components(self):
        pass

    def validate(self) -> bool:
        return True
"""


@pytest.fixture(params=["top_level", "inside_haywire"])
def package(
    request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[str]:
    """The probe package's dotted name, importable from ``tmp_path``; dropped from ``sys.modules`` after."""
    if request.param == "top_level":
        name = _NAME
        monkeypatch.syspath_prepend(str(tmp_path))
    else:
        name = f"haywire.{_NAME}"
        monkeypatch.setattr(haywire, "__path__", [*haywire.__path__, str(tmp_path)])
    yield name
    # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
    for module in [n for n in list(sys.modules) if n == name or n.startswith(f"{name}.")]:
        del sys.modules[module]


def _write(tmp_path: Path, init: str) -> None:
    package_dir = tmp_path / _NAME
    package_dir.mkdir()
    (package_dir / "haybale.toml").write_text(_TOML)
    (package_dir / "probe_state.py").write_text(_STATE)
    (package_dir / "__init__.py").write_text(init)


def _import_state(package: str) -> str:
    return f"from {package}.probe_state import ProbeState  # noqa: E402\n"


@pytest.mark.unit
def test_component_imported_above_library_raises(tmp_path: Path, package: str) -> None:
    _write(tmp_path, _import_state(package) + _LIBRARY)
    with pytest.raises(ImportError, match=re.escape(f"{package}.probe_state.ProbeState")):
        importlib.import_module(package)


@pytest.mark.unit
def test_component_imported_below_library_is_keyed_to_it(tmp_path: Path, package: str) -> None:
    _write(tmp_path, _LIBRARY + _import_state(package))
    module = importlib.import_module(package)
    assert module.ProbeState.class_identity.registry_key == "haybale-early-probe:state:ProbeState"
