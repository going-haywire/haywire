"""Run one shard of the test suite: ``pytest -p scripts.pytest_shards --shard 2/3`` (#595).

CI's unit tier runs as three jobs side by side (``.github/workflows/ci.yml``, ``shard``).
Each keeps the tests whose node id hashes to its shard and deselects the others, so every
test runs in exactly one shard, whatever the markers and the other plugins select, and a
test stays in its shard from run to run while its id stays the same.

The hash is CRC-32 of the node id, not Python's ``hash()``, which changes from one process
to the next: the xdist workers of a shard, and the shards on their machines, must all
agree on where a test goes. Tests are spread one by one, not file by file: the slowest
files take minutes, and whole files would leave one shard a minute or more behind the
others.

Without ``--shard`` the plugin changes nothing. Loaded from the command line only, so the
suite's own ``conftest.py`` does not know about it.
"""

from __future__ import annotations

import argparse
import zlib

import pytest


def _shard(text: str) -> tuple[int, int]:
    """Read ``K/N`` as shard K (counted from 1) of N."""
    index, _, count = text.partition("/")
    try:
        k, n = int(index), int(count)
    except ValueError:
        raise argparse.ArgumentTypeError(f"--shard wants K/N, such as 2/3, not {text!r}") from None
    if not 1 <= k <= n:
        raise argparse.ArgumentTypeError(f"--shard {text}: K must be between 1 and N")
    return k, n


def pytest_addoption(parser: pytest.Parser) -> None:
    """Add ``--shard K/N``."""
    parser.addoption(
        "--shard",
        type=_shard,
        default=None,
        metavar="K/N",
        help="run only shard K of N: the tests whose node id hashes to it (scripts/pytest_shards.py)",
    )


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    """Deselect the tests of the other shards, after every other plugin has chosen its own."""
    shard: tuple[int, int] | None = config.getoption("shard")
    if shard is None:
        return
    k, n = shard
    kept: list[pytest.Item] = []
    others: list[pytest.Item] = []
    for item in items:
        (kept if zlib.crc32(item.nodeid.encode()) % n == k - 1 else others).append(item)
    if others:
        config.hook.pytest_deselected(items=others)
        items[:] = kept
