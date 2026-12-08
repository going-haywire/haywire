"""resolve_block_target — pick the right subscription URL for Block."""

from __future__ import annotations

from pathlib import Path

import pytest


@pytest.mark.unit
def test_resolve_block_target_falls_back_to_aggregator_for_transitive(tmp_path: Path) -> None:
    """Transitive: via is a discovered stall, not a direct subscription.
    Fallback to the aggregator's [[markets]] URL (the only one the user controls).
    """
    from haywire.core.marketstall import (
        add_market_subscription_to_global,
        resolve_block_target,
    )

    global_path = tmp_path / "marketplace.toml"
    add_market_subscription_to_global(global_path, "https://agg.example/marketplace.toml")

    # via is a stall the user didn't directly subscribe to.
    target = resolve_block_target(
        global_path, "https://going-haywire.github.io/haywire/stalls/haybale-foo.toml"
    )
    assert target == "https://agg.example/marketplace.toml"


@pytest.mark.unit
def test_resolve_block_target_prefers_direct_stall_over_aggregator(tmp_path: Path) -> None:
    """Direct stall subscription wins over fallback to aggregator."""
    from haywire.core.marketstall import (
        add_market_subscription_to_global,
        add_stall_subscription_to_global,
        resolve_block_target,
    )

    global_path = tmp_path / "marketplace.toml"
    add_market_subscription_to_global(global_path, "https://agg.example/marketplace.toml")
    add_stall_subscription_to_global(global_path, "https://alice.example/marketstall.toml")

    target = resolve_block_target(global_path, "https://alice.example/marketstall.toml")
    assert target == "https://alice.example/marketstall.toml"
