"""scripts/pytest_shards.py: CI's three shards of the unit tier run every test once (#595).

Each test runs pytest in a subprocess on a small project, with the plugin loaded as ci.yml
loads it (``-p scripts.pytest_shards``) and, as there, xdist workers that collect on their own.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest_plugins = ["pytester"]

ROOT = Path(__file__).resolve().parents[2]
COUNT = 30
ALL_IDS = {f"test_many.py::test_{n}" for n in range(COUNT)}
_PASSED = re.compile(r"PASSED (test_many\.py::test_\d+)")


@pytest.fixture
def project(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> pytest.Pytester:
    monkeypatch.setenv("PYTHONPATH", str(ROOT))
    pytester.makepyfile(test_many="\n".join(f"def test_{n}():\n    pass\n" for n in range(COUNT)))
    return pytester


def _passed(project: pytest.Pytester, shard: str) -> list[str]:
    result = project.runpytest_subprocess(
        "-p", "scripts.pytest_shards", "--shard", shard, "-n", "2", "--dist", "worksteal", "-v"
    )
    assert result.ret == pytest.ExitCode.OK
    return _PASSED.findall(result.stdout.str())


def test_the_three_shards_together_run_every_test_exactly_once(project: pytest.Pytester) -> None:
    shards = [_passed(project, f"{k}/3") for k in (1, 2, 3)]

    assert sorted(test for shard in shards for test in shard) == sorted(ALL_IDS)
    assert all(shards), "a shard of 30 tests ran none: the split does not spread them"


@pytest.mark.parametrize("shard", ["0/3", "4/3", "2"], ids=["below-one", "above-n", "no-count"])
def test_a_shard_outside_its_count_is_refused_before_any_test_runs(
    project: pytest.Pytester, shard: str
) -> None:
    result = project.runpytest_subprocess("-p", "scripts.pytest_shards", "--shard", shard)

    assert result.ret == pytest.ExitCode.USAGE_ERROR
    assert "passed" not in result.stdout.str()
