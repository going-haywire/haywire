"""Provenance label derivation for the Library Browser — spec §7.4."""

from __future__ import annotations

import pytest


@pytest.mark.unit
def test_provenance_label_strips_user_paths_from_file_urls() -> None:
    """For file:// pasted-block subscriptions, the label uses 'pasted' instead of a path."""
    from haybale_marketplace.editors.library_browser_editor import derive_provenance_label
    from haywire.core.library.haybale import Haybale
    from haywire.core.marketstall import MarketplaceFile, Subscription

    haybale = Haybale(
        name="haybale-foo",
        version="0.1.0",
        via="file:///Users/me/.haywire/db/haybale-marketplace/stalls/haybale-foo.toml",
    )
    mf = MarketplaceFile(
        stalls=[Subscription(url="file:///Users/me/.haywire/db/haybale-marketplace/stalls/haybale-foo.toml")]
    )

    label = derive_provenance_label(haybale, mf)
    assert label is not None
    assert "pasted" in label.lower()
