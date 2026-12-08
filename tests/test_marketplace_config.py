"""Smoke-test that GLOBAL_MARKETPLACE_DIR lives in haybale_marketplace.config."""

from __future__ import annotations

import importlib

import pytest

# ─────────────────────────────────────────────────────────────────────────────
# The default file is the switching UI.
#
# There is no unsubscribe in the Library Browser, so changing channel means
# hand-editing this file. That makes it the one place a user is guaranteed to
# open — the alternatives have to be legible right there, not in a doc they
# would need to know to look for.
# ─────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def fresh_config(tmp_path, monkeypatch):
    """A reloaded config module rooted at a throwaway home."""
    monkeypatch.setattr("pathlib.Path.home", lambda: tmp_path)
    import haybale_marketplace.config as mp_cfg

    importlib.reload(mp_cfg)
    mp_cfg.ensure_marketplace_config()
    return mp_cfg, (mp_cfg.GLOBAL_MARKETPLACE_DIR / "marketplace.toml")


@pytest.mark.unit
def test_default_subscribes_to_the_official_feed_and_curated_stable(fresh_config):
    """Two markets: the framework's own libraries, and the curated catalogue.

    `stable` and not `latest` — its assertion (the set resolves and loads
    together) is the one a default should make, because a separate resolve per
    install is exactly what the runtime cannot check for itself.
    """
    import toml

    mp_cfg, path = fresh_config
    data = toml.loads(path.read_text())

    assert [m["url"] for m in data["markets"]] == [
        mp_cfg.OFFICIAL_FEED_URL,
        mp_cfg.CURATED_STABLE_URL,
    ]
    assert all(m["preference"] == [] and m["blocked"] == [] for m in data["markets"])


@pytest.mark.unit
def test_default_parses_with_the_consumer_parser(fresh_config):
    """It is a real subscription file, not just well-formed TOML."""
    from haywire.core.marketstall.parsing import parse_global_marketplace

    _, path = fresh_config
    parsed = parse_global_marketplace(path)

    assert len(parsed.markets) == 2
    assert parsed.stalls == []
    assert parsed.haybales == []


@pytest.mark.unit
def test_an_existing_file_is_never_touched(fresh_config):
    """The user's own edits and subscriptions outrank any default."""
    mp_cfg, path = fresh_config
    path.write_text('[[markets]]\nurl = "https://example.com/mine.toml"\n')

    mp_cfg.ensure_marketplace_config()

    assert path.read_text() == '[[markets]]\nurl = "https://example.com/mine.toml"\n'
