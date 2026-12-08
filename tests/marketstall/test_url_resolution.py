"""URL resolution for Add Source — spec §4.2, §4.3."""

from __future__ import annotations

import pytest


@pytest.mark.unit
def test_classify_blob_url_github() -> None:
    """Blob URLs are normalized to raw before persisting so refresh can fetch them directly."""
    from haywire.core.marketstall.url_resolution import InputForm, classify_input

    raw = "https://raw.githubusercontent.com/alice/cool-libs/main/marketstall.toml"
    result = classify_input("https://github.com/alice/cool-libs/blob/main/marketstall.toml")
    assert result.form is InputForm.BLOB_URL
    assert result.fetch_url == raw
    assert result.persist_url == raw


@pytest.mark.unit
def test_classify_raw_url_github_with_refs_heads() -> None:
    """The extended ref form `refs/heads/<branch>` is a valid raw URL and must persist unchanged.

    Regression: previously the refresh pipeline rewrote this through blob form,
    which is only valid for short refs, and ended up fetching an HTML page.
    """
    from haywire.core.marketstall.url_resolution import InputForm, classify_input

    url = (
        "https://raw.githubusercontent.com/going-haywire/haybale-visiongraph/"
        "refs/heads/master/marketstall.toml"
    )
    result = classify_input(url)
    assert result.form is InputForm.RAW_URL
    assert result.fetch_url == url
    assert result.persist_url == url


@pytest.mark.unit
def test_classify_pasted_toml_block() -> None:
    """Form 4: pasted TOML, not a URL."""
    from haywire.core.marketstall.url_resolution import InputForm, classify_input

    block = '[[haybales]]\nname = "haybale-foo"\nversion = "0.1.0"\n'
    result = classify_input(block)
    assert result.form is InputForm.PASTED_BLOCK
    assert result.toml_body == block
