"""The browser-test harness port: one block of ports per checkout, one port per xdist worker.

The expected values come from the docstring of ``tests/ui/harness/ports.py``: a checkout's block
is derived from its path, the blocks lie in 10000-19999, and each worker takes the next port in its
checkout's block (``harness_port``'s docstring: ``gw0``, ``gw1``, ...; empty without xdist).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from tests.ui.harness.ports import PORTS_PER_CHECKOUT, base_port, harness_port

_CHECKOUT = Path("/home/dev/.t3/worktrees/haywire-repo/fix-edge-drag")


def test_every_process_of_a_checkout_finds_the_same_block() -> None:
    """Each xdist worker computes its port itself: with different bases, two workers could share one."""
    script = (
        "from pathlib import Path; from tests.ui.harness.ports import base_port;"
        f" print(base_port(Path({str(_CHECKOUT)!r})))"
    )
    root = Path(__file__).resolve().parents[3]
    seen = {
        int(
            subprocess.run(
                [sys.executable, "-c", script],
                cwd=root,
                env={**os.environ, "PYTHONHASHSEED": seed},
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        )
        for seed in ("1", "2")
    }

    assert seen == {base_port(_CHECKOUT)}


def test_two_checkouts_get_disjoint_blocks() -> None:
    main = base_port(Path("/Volumes/Ddrive/haywire/haywire-repo"))
    worktree = base_port(Path("/Users/dev/.t3/worktrees/haywire-repo/chore-parallel-work"))

    assert abs(main - worktree) >= PORTS_PER_CHECKOUT


def test_every_block_lies_between_the_studio_and_the_ephemeral_ports() -> None:
    """Over enough checkouts that every block is met, the lowest and the highest included.

    The blocks start at multiples of the block size, so two checkouts' blocks are the same or disjoint.
    """
    blocks = {base_port(Path("/w") / f"checkout-{i}") for i in range(5000)}

    assert min(blocks) >= 10000
    assert max(blocks) + PORTS_PER_CHECKOUT <= 20000
    assert all((port - 10000) % PORTS_PER_CHECKOUT == 0 for port in blocks)


def test_each_worker_gets_its_own_port_in_the_block() -> None:
    base = base_port(_CHECKOUT)

    assert harness_port(_CHECKOUT, "") == base
    assert harness_port(_CHECKOUT, "gw0") == base
    assert harness_port(_CHECKOUT, "gw3") == base + 3
