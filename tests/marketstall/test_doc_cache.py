"""Doc-body cache primitives: docs_cache_dir, fetch_doc, gc_doc_dirs."""

from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from haywire.core.marketstall import cache as cache_mod
from haywire.core.marketstall.cache import docs_cache_dir, fetch_doc, gc_doc_dirs


def test_docs_cache_dir_partitions_by_library(tmp_path):
    d = docs_cache_dir("haybale-image", cache_dir=tmp_path)
    assert d == tmp_path / "docs" / "haybale-image"


def test_fetch_doc_caches_then_serves_from_cache(tmp_path, monkeypatch):
    calls = {"n": 0}

    class _Resp:
        def __init__(self, body):
            self._body = body

        def read(self):
            return self._body.encode("utf-8")

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(url, *, timeout):
        calls["n"] += 1
        if calls["n"] == 1:
            return _Resp("# Docs")
        raise OSError("network down")

    monkeypatch.setattr(cache_mod, "_urlopen", fake_urlopen)

    # First call: FRESH, writes cache.
    assert fetch_doc("http://x/OVERVIEW.md", "lib", cache_dir=tmp_path) == "# Docs"
    # Second call: network fails, but cache serves the body.
    assert fetch_doc("http://x/OVERVIEW.md", "lib", cache_dir=tmp_path) == "# Docs"
    assert (docs_cache_dir("lib", cache_dir=tmp_path)).is_dir()


def test_fetch_doc_returns_none_when_unreachable_and_uncached(tmp_path, monkeypatch):
    def fake_urlopen(url, *, timeout):
        raise OSError("network down")

    monkeypatch.setattr(cache_mod, "_urlopen", fake_urlopen)
    assert fetch_doc("http://x/OVERVIEW.md", "lib", cache_dir=tmp_path) is None


_DAY = 24 * 60 * 60


def _doc_dir_read_days_ago(cache_dir: Path, library: str, days: float) -> Path:
    """A library's doc folder whose docs were last read *days* ago."""
    d = docs_cache_dir(library, cache_dir=cache_dir)
    d.mkdir(parents=True)
    (d / "page.toml").write_text("# Docs", encoding="utf-8")
    stamp = time.time() - days * _DAY
    os.utime(d, (stamp, stamp))
    return d


@pytest.mark.parametrize(("days", "survives"), [(89, True), (91, False)])
def test_gc_doc_dirs_collects_a_folder_unread_past_the_window(tmp_path, days, survives):
    """A library no catalog passed in is collected only once unread for 90 days (#517)."""
    d = _doc_dir_read_days_ago(tmp_path, "other-project-lib", days)
    gc_doc_dirs(set(), cache_dir=tmp_path)
    assert d.is_dir() is survives


def test_gc_doc_dirs_keeps_the_catalogs_libraries_however_long_unread(tmp_path):
    d = _doc_dir_read_days_ago(tmp_path, "in-catalog", 365)
    gc_doc_dirs({"in-catalog"}, cache_dir=tmp_path)
    assert d.is_dir()


def test_reading_docs_from_the_cache_offline_counts_as_a_read(tmp_path, monkeypatch):
    """Overwriting or reading a cached file leaves the folder's mtime alone; fetch_doc stamps it."""

    def offline(url, *, timeout):
        raise OSError("network down")

    d = docs_cache_dir("lib", cache_dir=tmp_path)
    cache_mod.cache_write("http://x/OVERVIEW.md", "# Docs", cache_dir=d)
    stamp = time.time() - 91 * _DAY
    os.utime(d, (stamp, stamp))
    monkeypatch.setattr(cache_mod, "_urlopen", offline)

    assert fetch_doc("http://x/OVERVIEW.md", "lib", cache_dir=tmp_path) == "# Docs"
    gc_doc_dirs(set(), cache_dir=tmp_path)

    assert d.is_dir()


def test_gc_doc_dirs_missing_dir_is_zero(tmp_path):
    assert gc_doc_dirs({"anything"}, cache_dir=tmp_path) == 0
