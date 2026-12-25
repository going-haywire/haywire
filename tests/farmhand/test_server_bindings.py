"""The farmhand server's settings bindings end with the test that uses it (#672).

The server's library system binds every library settings class to its own registry. They
were left so for the rest of the worker's run, and a later test that wrote a setting through
the session registry read the default back from a bare ``NodeSkinSettings()``. The leak
shows only in one order, in one process: the session library system first, a farmhand test
next, the reader last. xdist can split a module's tests across workers, so the three run in
a pytest subprocess of their own, in the order they are written.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = ["pytester"]
pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]

_CONFTEST = """
pytest_plugins = ["tests.conftest", "tests.farmhand.conftest"]
"""

_ORDER = """
from haybale_graph_editor.settings.node_skin_settings import NodeSkinSettings


def test_the_session_library_system_is_built_first(library_system):
    pass


def test_a_farmhand_test_uses_the_server(farmhand_server):
    pass


def test_a_setting_written_through_the_session_registry_is_read_back(library_system):
    registry = library_system.get_settings_registry()
    registry.set_global("ui.node.skin.pin_gutter", 31)
    try:
        assert NodeSkinSettings().pin_gutter == 31
    finally:
        registry.reset_global("ui.node.skin.pin_gutter")
"""


def test_a_settings_class_reads_the_session_registry_after_a_farmhand_test(
    pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(test_order=_ORDER)

    result = pytester.runpytest_subprocess("-p", "no:cacheprovider")

    result.assert_outcomes(passed=3)
