"""The tiers-apart guard (``tests/tiers_apart.py``), through real runs of a small project.

Each test runs pytest in a subprocess on a project of one plain test and one ``browser`` test,
with the guard registered as ``tests/conftest.py`` registers it (#538).
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

ROOT = Path(__file__).resolve().parent.parent

_CONFTEST = """
from tests.tiers_apart import TiersApart

def pytest_configure(config):
    config.addinivalue_line("markers", "browser: a browser test")
    config.pluginmanager.register(TiersApart(), "tiers-apart")
"""

_TESTS = """
import pytest

def test_plain():
    pass

@pytest.mark.browser
def test_in_a_browser():
    pass
"""

_BOTH_IDS = ["test_tiers.py::test_plain", "test_tiers.py::test_in_a_browser"]
_WORKSTEAL = ["-n", "2", "--dist", "worksteal"]


@pytest.fixture
def project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    pytester.makeconftest(_CONFTEST)
    pytester.makepyfile(test_tiers=_TESTS)
    return pytester


@pytest.mark.parametrize("selection", [[], _BOTH_IDS], ids=["the-whole-project", "node-ids"])
def test_a_worksteal_run_of_both_tiers_stops_once_before_any_test(
    project: pytest.Pytester, selection: list[str]
) -> None:
    """Under worksteal a worker that ran browser tests can steal async ones, which then fail."""
    result = project.runpytest_subprocess(*_WORKSTEAL, *selection)

    result.assert_outcomes()
    assert result.ret == pytest.ExitCode.INTERRUPTED
    out = result.stdout.str()
    # Once, not once per worker; both commands are the ones docs/guides/development.md gives.
    assert out.count('uv run pytest -m "not browser and not perf" -n 4 --dist worksteal') == 1
    assert out.count("uv run pytest -m browser -n 4 --dist worksteal") == 1


@pytest.mark.parametrize(
    "selection",
    [["-m", "browser"], ["-m", "not browser"], ["test_tiers.py::test_in_a_browser"]],
    ids=["browser-tier", "the-rest", "one-node-id"],
)
def test_a_worksteal_run_of_one_tier_runs(project: pytest.Pytester, selection: list[str]) -> None:
    result = project.runpytest_subprocess(*_WORKSTEAL, *selection)

    result.assert_outcomes(passed=1)


@pytest.mark.parametrize("mode", [[], ["-n", "2", "--dist", "load"]], ids=["serial", "dist-load"])
def test_a_run_of_both_tiers_without_worksteal_runs(project: pytest.Pytester, mode: list[str]) -> None:
    """The browser-last sort covers a serial run, and ``load`` hands out tests in collection order."""
    result = project.runpytest_subprocess(*mode)

    result.assert_outcomes(passed=2)
