"""resolve_and_subscribe — spec §4.3 orchestration."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest

from haywire.core.marketstall import cache as marketstall_cache


@pytest.mark.unit
def test_subscribe_marketstall_blob_url(tmp_path: Path) -> None:
    """A blob URL pointing at a marketstall (haybales only) → [[stalls]] entry.

    The persisted URL is the raw form (directly fetchable), not the original
    blob URL — refresh fetches `sub.url` with no re-classification, so blob
    URLs would return HTML.
    """
    from haywire.core.marketstall import resolve_and_subscribe
    from haywire.core.marketstall.parsing import parse_global_marketplace

    global_path = tmp_path / "marketplace.toml"
    paste_dir = tmp_path / "stalls"

    body = '[[haybales]]\nname = "haybale-foo"\nversion = "0.1.0"\n'
    with patch.object(marketstall_cache, "_urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value.read.return_value = body.encode()
        result = resolve_and_subscribe(
            global_path,
            "https://github.com/alice/cool-libs/blob/main/marketstall.toml",
            paste_dir=paste_dir,
            cache_dir=tmp_path / "cache",
        )

    assert result.kind == "stall"
    assert result.persist_url == ("https://raw.githubusercontent.com/alice/cool-libs/main/marketstall.toml")

    mf = parse_global_marketplace(global_path)
    assert len(mf.stalls) == 1
    assert mf.stalls[0].url == result.persist_url


@pytest.mark.unit
def test_subscribe_marketplace_with_inline_haybales(tmp_path: Path) -> None:
    """A body with [[markets]] (or [[stalls]]) is a marketplace → [[markets]] entry."""
    from haywire.core.marketstall import resolve_and_subscribe
    from haywire.core.marketstall.parsing import parse_global_marketplace

    global_path = tmp_path / "marketplace.toml"

    body = (
        "[[stalls]]\n"
        'url = "https://other.example/marketstall.toml"\n'
        "preference = []\n"
        "blocked = []\n"
        "\n"
        "[[haybales]]\n"
        'name = "haybale-inline"\n'
        'version = "0.1.0"\n'
    )
    with patch.object(marketstall_cache, "_urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value.read.return_value = body.encode()
        result = resolve_and_subscribe(
            global_path,
            "https://aggregator.example/marketplace.toml",
            paste_dir=tmp_path / "stalls",
            cache_dir=tmp_path / "cache",
        )

    assert result.kind == "market"

    mf = parse_global_marketplace(global_path)
    assert len(mf.markets) == 1


@pytest.mark.unit
def test_subscribe_raw_url_persists_as_is(tmp_path: Path) -> None:
    """A raw URL is fetched and persisted unchanged — it is already directly fetchable."""
    from haywire.core.marketstall import resolve_and_subscribe
    from haywire.core.marketstall.parsing import parse_global_marketplace

    global_path = tmp_path / "marketplace.toml"

    url = "https://raw.githubusercontent.com/alice/cool-libs/main/marketstall.toml"
    body = '[[haybales]]\nname = "haybale-foo"\nversion = "0.1.0"\n'
    with patch.object(marketstall_cache, "_urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value.read.return_value = body.encode()
        result = resolve_and_subscribe(
            global_path,
            url,
            paste_dir=tmp_path / "stalls",
            cache_dir=tmp_path / "cache",
        )

    assert result.persist_url == url
    mf = parse_global_marketplace(global_path)
    assert mf.stalls[0].url == result.persist_url


@pytest.mark.unit
def test_subscribe_pasted_toml_block_writes_file(tmp_path: Path) -> None:
    """Pasted TOML block is written to paste_dir/<dist-name>.toml and referenced as file://."""
    from haywire.core.marketstall import resolve_and_subscribe
    from haywire.core.marketstall.parsing import parse_global_marketplace

    global_path = tmp_path / "marketplace.toml"
    paste_dir = tmp_path / "stalls"

    block = '[[haybales]]\nname = "haybale-pasted"\nversion = "0.1.0"\n'
    result = resolve_and_subscribe(
        global_path,
        block,
        paste_dir=paste_dir,
        cache_dir=tmp_path / "cache",
    )

    assert result.kind == "stall"
    assert result.persist_url.startswith("file://")
    assert "haybale-pasted.toml" in result.persist_url

    # The file should exist on disk.
    written_file = paste_dir / "haybale-pasted.toml"
    assert written_file.is_file()
    assert "haybale-pasted" in written_file.read_text()

    # The subscription points at the file:// URL.
    mf = parse_global_marketplace(global_path)
    assert mf.stalls[0].url == result.persist_url


@pytest.mark.unit
def test_subscribe_pasted_block_without_haybales_raises(tmp_path: Path) -> None:
    """A pasted TOML block must contain [[haybales]] (it's a marketstall by definition)."""
    from haywire.core.marketstall import SubscribeError, resolve_and_subscribe

    block = '[[markets]]\nurl = "https://x.example/m.toml"\npreference = []\nblocked = []\n'
    with pytest.raises(SubscribeError):
        resolve_and_subscribe(
            tmp_path / "marketplace.toml",
            block,
            paste_dir=tmp_path / "stalls",
            cache_dir=tmp_path / "cache",
        )


# ── Two-phase API: resolve_source / subscribe ────────────────────────────────
#
# The split exists so a UI can show what a source offers, and which names it
# collides with, BEFORE the subscription is written. The load-bearing property
# is that resolve_source leaves the disk untouched.


@pytest.mark.unit
def test_resolve_source_writes_nothing(tmp_path: Path) -> None:
    from haywire.core.marketstall import resolve_source

    global_path = tmp_path / "marketplace.toml"
    body = '[[haybales]]\nname = "haybale-foo"\nversion = "0.1.0"\n'

    with patch.object(marketstall_cache, "_urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value.read.return_value = body.encode()
        resolved = resolve_source("https://alice.example/marketstall.toml", cache_dir=tmp_path / "cache")

    assert resolved.kind == "stall"
    assert not global_path.exists()


@pytest.mark.unit
def test_resolve_source_reports_offered_haybales(tmp_path: Path) -> None:
    """The probe step needs the package list to show and to collide against."""
    from haywire.core.marketstall import resolve_source

    body = (
        '[[haybales]]\nname = "haybale-foo"\nversion = "0.1.0"\n\n'
        '[[haybales]]\nname = "haybale-bar"\nversion = "0.2.0"\n'
    )
    with patch.object(marketstall_cache, "_urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value.read.return_value = body.encode()
        resolved = resolve_source("https://alice.example/marketstall.toml", cache_dir=tmp_path / "cache")

    assert [h.name for h in resolved.haybales] == ["haybale-foo", "haybale-bar"]


@pytest.mark.unit
def test_abandoning_after_resolve_leaves_nothing_behind(tmp_path: Path) -> None:
    """The whole point of the split: probe a source, decline, change nothing."""
    from haywire.core.marketstall import resolve_source

    global_path = tmp_path / "marketplace.toml"
    paste_dir = tmp_path / "stalls"
    block = '[[haybales]]\nname = "haybale-pasted"\nversion = "0.1.0"\n'

    resolve_source(block, cache_dir=tmp_path / "cache")

    assert not global_path.exists()
    assert not paste_dir.exists()


@pytest.mark.unit
def test_resolve_source_rejects_unsafe_paste_name_before_writing(tmp_path: Path) -> None:
    """A path-traversal name must fail on the read step, not at write time."""
    from haywire.core.marketstall import SubscribeError, resolve_source

    block = '[[haybales]]\nname = "../../evil"\nversion = "0.1.0"\n'

    with pytest.raises(SubscribeError):
        resolve_source(block, cache_dir=tmp_path / "cache")


@pytest.mark.unit
def test_resolve_source_detects_a_marketplace(tmp_path: Path) -> None:
    from haywire.core.marketstall import resolve_source

    body = '[[stalls]]\nurl = "https://bob.example/marketstall.toml"\n'
    with patch.object(marketstall_cache, "_urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value.read.return_value = body.encode()
        resolved = resolve_source("https://alice.example/marketplace.toml", cache_dir=tmp_path / "cache")

    assert resolved.kind == "market"


@pytest.mark.unit
def test_phases_compose_to_the_same_result_as_the_one_shot(tmp_path: Path) -> None:
    """The split must not change what resolve_and_subscribe returns."""
    from haywire.core.marketstall import resolve_and_subscribe, resolve_source, subscribe

    body = '[[haybales]]\nname = "haybale-foo"\nversion = "0.1.0"\n'

    split_dir = tmp_path / "split"
    one_dir = tmp_path / "one"
    split_dir.mkdir()
    one_dir.mkdir()

    with patch.object(marketstall_cache, "_urlopen") as mock_open:
        mock_open.return_value.__enter__.return_value.read.return_value = body.encode()
        resolved = resolve_source("https://alice.example/marketstall.toml", cache_dir=split_dir / "cache")
        split = subscribe(resolved, split_dir / "marketplace.toml", paste_dir=split_dir / "stalls")
        one = resolve_and_subscribe(
            one_dir / "marketplace.toml",
            "https://alice.example/marketstall.toml",
            paste_dir=one_dir / "stalls",
            cache_dir=one_dir / "cache",
        )

    assert split == one
