"""ParsedRef sanity and Protocol shape tests."""

from __future__ import annotations

import pytest


@pytest.mark.unit
def test_github_matches_github_com() -> None:
    from haywire.core.marketstall.host_providers.github import GitHubProvider

    p = GitHubProvider()
    assert p.matches("github.com") is True
    assert p.matches("gitlab.com") is False
    assert p.matches("example.com") is False


@pytest.mark.unit
def test_github_parse_blob_url() -> None:
    from haywire.core.marketstall.host_providers.github import GitHubProvider

    p = GitHubProvider()
    parsed = p.parse_blob_url("https://github.com/alice/cool-libs/blob/main/marketstall.toml")
    assert parsed is not None
    assert parsed.owner == "alice"
    assert parsed.repo == "cool-libs"
    assert parsed.ref == "main"
    assert parsed.path == "marketstall.toml"


@pytest.mark.unit
def test_github_parse_blob_url_returns_none_for_non_github() -> None:
    from haywire.core.marketstall.host_providers.github import GitHubProvider

    p = GitHubProvider()
    assert p.parse_blob_url("https://gitlab.com/x/y/-/blob/main/file.toml") is None
    assert p.parse_blob_url("https://github.com/alice/cool-libs") is None  # no /blob/
    assert p.parse_blob_url("not a url") is None


@pytest.mark.unit
def test_github_roundtrip_blob_to_raw_to_blob() -> None:
    from haywire.core.marketstall.host_providers.github import GitHubProvider

    p = GitHubProvider()
    original = "https://github.com/alice/cool-libs/blob/main/marketstall.toml"
    parsed = p.parse_blob_url(original)
    assert parsed is not None
    raw = p.raw_url(parsed.owner, parsed.repo, parsed.ref, parsed.path)
    reparsed = p.parse_raw_url(raw)
    assert reparsed == parsed
    assert p.blob_url(reparsed.owner, reparsed.repo, reparsed.ref, reparsed.path) == original
