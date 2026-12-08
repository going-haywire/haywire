"""A deprecated Author API name: served with a notice, recorded for the library (ADR 0085)."""

from __future__ import annotations

import importlib
import sys
import textwrap

import pytest

import haywire.api as component
from haywire.core.errors import ErrorSeverity
from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.core.library.deprecated_names import (
    DeprecatedName,
    HaywireDeprecationWarning,
    recorded_deprecations,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def ledger():
    previous = get_error_ledger()
    fresh = ErrorLedger(max_entries=5)
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


@pytest.fixture
def old_name(monkeypatch):
    """``haywire.api.OldNode`` deprecated in favour of ``BaseNode``."""
    entry = DeprecatedName("haywire.core.node:BaseNode", "haywire.api.BaseNode", "9.9.0")
    monkeypatch.setitem(component._DEPRECATED, "OldNode", entry)


@pytest.fixture
def library_module(tmp_path, monkeypatch):
    """An importable module that imports the deprecated name."""
    (tmp_path / "lib_using_old_name.py").write_text(
        textwrap.dedent(
            """
            from haywire.api import OldNode


            class Mine(OldNode):
                pass
            """
        )
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    yield "lib_using_old_name"
    sys.modules.pop("lib_using_old_name", None)


def test_outside_a_library_import_nothing_is_recorded(old_name, ledger) -> None:
    with pytest.warns(HaywireDeprecationWarning):
        _ = component.OldNode
    assert ledger.query().total == 0


@pytest.mark.filterwarnings("ignore::haywire.core.library.deprecated_names.HaywireDeprecationWarning")
def test_the_import_of_a_library_module_records_one_warning(old_name, library_module, ledger) -> None:
    with recorded_deprecations(library_module):
        importlib.import_module(library_module)
    entries = ledger.query().entries
    assert len(entries) == 1
    assert entries[0].severity is ErrorSeverity.WARNING
    assert entries[0].module_name == library_module
    assert "haywire.api.OldNode is deprecated" in entries[0].message
