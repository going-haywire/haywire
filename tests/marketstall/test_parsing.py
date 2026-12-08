"""Entry parsers — single-entry dict-to-dataclass conversions."""

from __future__ import annotations

from pathlib import Path

import pytest

from haywire.core.marketstall.errors import MalformedMarketplaceError


@pytest.mark.unit
def test_parse_global_marketplace_all_three_sections(tmp_path: Path) -> None:
    from haywire.core.marketstall.parsing import parse_global_marketplace

    f = tmp_path / "marketplace.toml"
    f.write_text(
        "[[markets]]\n"
        'url = "https://aggregator.example/marketplace.toml"\n'
        "preference = []\n"
        "blocked = []\n"
        "\n"
        "[[stalls]]\n"
        'url = "https://alice.example/marketstall.toml"\n'
        'ignores = ["haybale-skip"]\n'
        'blocked = ["haybale-untrusted"]\n'
        "\n"
        "[[haybales]]\n"
        'name = "haybale-inline"\n'
        'version = "0.1.0"\n'
    )
    mf = parse_global_marketplace(f)
    assert len(mf.markets) == 1
    assert mf.markets[0].url == "https://aggregator.example/marketplace.toml"
    assert len(mf.stalls) == 1
    assert mf.stalls[0].blocked == ["haybale-untrusted"]
    assert len(mf.haybales) == 1
    assert mf.haybales[0].name == "haybale-inline"


@pytest.mark.unit
def test_parse_global_marketplace_malformed_toml_raises(tmp_path: Path) -> None:
    from haywire.core.marketstall.parsing import parse_global_marketplace

    f = tmp_path / "marketplace.toml"
    f.write_text("this is = not valid TOML [[")
    with pytest.raises(MalformedMarketplaceError):
        parse_global_marketplace(f)


@pytest.mark.unit
def test_parse_project_marketplace_both_sections(tmp_path: Path) -> None:
    from haywire.core.marketstall.parsing import parse_project_marketplace

    f = tmp_path / "marketplace.toml"
    f.write_text(
        "[[heaps]]\n"
        'name = "haybale-my-project"\n'
        'path = "/abs/path/to/proj"\n'
        'label = "My Project"\n'
        "\n"
        "[[caches]]\n"
        'name = "haybale-foo"\n'
        'version = "0.1.0"\n'
        'via = "https://feed.example/marketstall.toml"\n'
        'last_seen = "2026-05-20T00:00:00Z"\n'
        "stale = false\n"
    )
    pm = parse_project_marketplace(f)
    assert len(pm.heaps) == 1
    assert pm.heaps[0]["name"] == "haybale-my-project"
    assert len(pm.caches) == 1
    assert pm.caches[0].via == "https://feed.example/marketstall.toml"
    assert pm.caches[0].stale is False


@pytest.mark.unit
def test_parse_project_marketplace_drops_global_only_sections(tmp_path: Path) -> None:
    """[[markets]] and [[stalls]] don't belong in a project file; silently dropped."""
    from haywire.core.marketstall.parsing import parse_project_marketplace

    f = tmp_path / "marketplace.toml"
    f.write_text('[[markets]]\nurl = "https://x.example/m.toml"\npreference = []\nblocked = []\n')
    pm = parse_project_marketplace(f)
    # No markets attribute exists on ProjectMarketplaceFile; the section is silently skipped.
    assert pm.heaps == []
    assert pm.caches == []


@pytest.mark.unit
def test_parse_marketstall_body_silently_drops_extra_sections() -> None:
    """A marketstall must not contain [[markets]] etc.; if it does, drop them silently per §2."""
    from haywire.core.marketstall.parsing import parse_marketstall_body

    body = (
        "[[markets]]\n"
        'url = "https://x.example/m.toml"\n'
        "preference = []\n"
        "blocked = []\n"
        "\n"
        "[[haybales]]\n"
        'name = "haybale-foo"\n'
        'version = "0.1.0"\n'
    )
    haybales = parse_marketstall_body(body)
    assert len(haybales) == 1
    assert haybales[0].name == "haybale-foo"


@pytest.mark.unit
def test_parse_remote_marketplace_body_collects_stalls_and_haybales() -> None:
    from haywire.core.marketstall.parsing import parse_remote_marketplace_body

    body = (
        "[[stalls]]\n"
        'url = "https://going-haywire.github.io/haywire/stalls/haybale-core.toml"\n'
        "preference = []\n"
        "blocked = []\n"
        "\n"
        "[[haybales]]\n"
        'name = "haybale-inline"\n'
        'version = "0.2.0"\n'
    )
    contents = parse_remote_marketplace_body(body)
    assert len(contents.stall_urls) == 1
    assert contents.stall_urls[0] == "https://going-haywire.github.io/haywire/stalls/haybale-core.toml"
    assert len(contents.haybales) == 1
    assert contents.haybales[0].name == "haybale-inline"


@pytest.mark.unit
def test_parse_remote_marketplace_body_ignores_nested_markets() -> None:
    """One-level-deep resolution per §8.1: [[markets]] in a remote marketplace are dropped."""
    from haywire.core.marketstall.parsing import parse_remote_marketplace_body

    body = (
        "[[markets]]\n"
        'url = "https://other-aggregator.example/marketplace.toml"\n'
        "preference = []\n"
        "blocked = []\n"
    )
    contents = parse_remote_marketplace_body(body)
    assert contents.stall_urls == []
    assert contents.haybales == []


@pytest.mark.unit
def test_serialize_global_marketplace_roundtrip(tmp_path: Path) -> None:
    from haywire.core.library.haybale import Haybale
    from haywire.core.marketstall.parsing import (
        parse_global_marketplace,
        serialize_global_marketplace,
    )
    from haywire.core.marketstall.types import MarketplaceFile, Subscription

    original = MarketplaceFile(
        markets=[Subscription(url="https://agg.example/marketplace.toml")],
        stalls=[
            Subscription(
                url="https://alice.example/marketstall.toml",
                preference=["haybale-preferred"],
                blocked=["haybale-untrusted"],
            )
        ],
        haybales=[Haybale(name="haybale-inline", version="0.1.0")],
    )

    f = tmp_path / "marketplace.toml"
    f.write_text(serialize_global_marketplace(original))
    reparsed = parse_global_marketplace(f)
    assert reparsed.markets[0].url == original.markets[0].url
    assert reparsed.stalls[0].blocked == original.stalls[0].blocked
    assert reparsed.haybales[0].name == "haybale-inline"


@pytest.mark.unit
def test_serialize_project_marketplace_roundtrip(tmp_path: Path) -> None:
    from haywire.core.library.haybale import Haybale
    from haywire.core.marketstall.parsing import (
        parse_project_marketplace,
        serialize_project_marketplace,
    )
    from haywire.core.marketstall.types import ProjectMarketplaceFile

    original = ProjectMarketplaceFile(
        heaps=[{"name": "haybale-x", "path": "/abs/path/x"}],
        caches=[
            Haybale(
                name="haybale-foo",
                version="0.1.0",
                via="https://feed.example/marketstall.toml",
                last_seen="2026-05-20T00:00:00Z",
                stale=False,
            )
        ],
    )

    f = tmp_path / "marketplace.toml"
    f.write_text(serialize_project_marketplace(original))
    reparsed = parse_project_marketplace(f)
    assert reparsed.heaps[0]["name"] == "haybale-x"
    assert reparsed.caches[0].via == "https://feed.example/marketstall.toml"


@pytest.mark.unit
def test_parse_haybale_entry_requires_version():
    """`version` is required. Parsing to "" silently disables update reporting
    (refresh skips entries with a falsy version), so absence must be loud.
    """
    from haywire.core.marketstall.errors import MalformedMarketplaceError
    from haywire.core.marketstall.parsing import _parse_haybale_entry

    with pytest.raises(MalformedMarketplaceError, match="version"):
        _parse_haybale_entry({"name": "haybale-foo"})
