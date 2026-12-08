"""The unreachable-origin remedy links to the page that can actually help.

Two things are knowable at that point and both narrow the advice: the
transport (an SSH remote fails over keys, an HTTPS one over tokens) and the
host (``resolve_host`` honours ``[[hosts]]`` config, so a self-hosted GitLab
resolves to the GitLab provider). Getting either wrong sends the reader to a
page that cannot help them.
"""

from __future__ import annotations

import pytest

from haywire.core.publishing.pipeline.steps.preconditions import (
    SHARING_GUIDE_URL,
    _unreachable_failure,
)


def _unreachable_remedy(remote_url: str, hostname: str) -> str:
    """The failure's user-visible text, remedy plus link, as one string.

    The link travels on `doc_url` so the UI can render an anchor; these tests
    care only that the RIGHT url is chosen, so they flatten it back.
    """
    failure = _unreachable_failure(remote_url, hostname, "probe failed")
    return f"{failure.remedy}\n{failure.doc_label}: {failure.doc_url}"


pytestmark = pytest.mark.unit


def test_an_unrecognized_host_falls_back_to_the_guide() -> None:
    """No link is invented from the hostname: a wrong URL looks authoritative."""
    remedy = _unreachable_remedy("git@git.example.org:someone/repo.git", "git.example.org")

    assert SHARING_GUIDE_URL in remedy
    assert "git.example.org/docs" not in remedy


def test_a_configured_self_hosted_host_gets_its_providers_docs(monkeypatch, tmp_path) -> None:
    """The payoff of routing through resolve_host: a [[hosts]] entry naming
    gitlab makes a self-hosted instance link GitLab's own docs.
    """
    config = tmp_path / "config.toml"
    config.write_text('[[hosts]]\nhostname = "git.acme.dev"\nprovider = "gitlab"\n')
    monkeypatch.setattr("haywire.core.marketstall.host_providers.config._user_config_path", lambda: config)

    remedy = _unreachable_remedy("git@git.acme.dev:someone/repo.git", "git.acme.dev")

    assert "docs.gitlab.com" in remedy
    assert SHARING_GUIDE_URL not in remedy


def test_sharing_guide_url_names_a_real_anchor_in_the_guide() -> None:
    """The #44-git-remote-requirements fragment must match a real heading."""
    from pathlib import Path as _Path

    repo_root = _Path(__file__).resolve().parents[2]
    guide = repo_root / "docs" / "guides" / "sharing-libraries.md"
    if not guide.is_file():
        pytest.skip("docs/ is absent (installed copy, not a checkout)")

    fragment = SHARING_GUIDE_URL.rsplit("#", 1)[1]
    # mkdocs slugifies "### 4.4 Git remote requirements" to
    # "44-git-remote-requirements": lowercase, dots dropped, spaces to dashes.
    headings = {
        "".join(c for c in line.lstrip("#").strip().lower() if c.isalnum() or c == " ").replace(" ", "-")
        for line in guide.read_text().splitlines()
        if line.startswith("#")
    }
    assert fragment in headings, f"{fragment!r} matches no heading in the guide"
