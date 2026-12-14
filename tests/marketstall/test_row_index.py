"""A library not installed is read from its index in its repository, at the catalog row's release (#506)."""

from __future__ import annotations

import pytest

from haywire.core.library.haybale import Haybale
from haywire.core.marketstall.row_index import example_url, fetch_row_index
from tests.marketstall import fake_remote
from tests.marketstall.fake_remote import FACE_MASK, ROW

pytestmark = pytest.mark.unit


def test_the_index_of_a_pypi_row_is_read_at_its_ref(monkeypatch, tmp_path) -> None:
    requested = fake_remote.serve_index(monkeypatch, tmp_path)

    index = fetch_row_index(ROW)

    assert requested == [fake_remote.INDEX_URL]
    assert index is not None
    assert FACE_MASK in index.nodes


def test_a_fetched_index_is_read_again_from_the_cache_when_offline(monkeypatch, tmp_path) -> None:
    fake_remote.serve_index(monkeypatch, tmp_path)
    fetch_row_index(ROW)
    fake_remote.serve(monkeypatch, tmp_path, {})

    assert fetch_row_index(ROW) is not None


def test_an_index_of_another_version_than_the_row_is_not_read(monkeypatch, tmp_path) -> None:
    """The examples shown must be those of the version that would be installed."""
    fake_remote.serve_index(monkeypatch, tmp_path, version="2.0.0")

    assert fetch_row_index(ROW) is None


def test_an_unreachable_index_is_none(monkeypatch, tmp_path) -> None:
    fake_remote.serve(monkeypatch, tmp_path, {})

    assert fetch_row_index(ROW) is None


def test_a_row_without_a_ref_is_not_fetched(monkeypatch, tmp_path) -> None:
    """No ref is guessed: the URL would name a commit nobody published."""
    requested = fake_remote.serve_index(monkeypatch, tmp_path)
    row = Haybale(
        name=ROW.name, version=ROW.version, origin=ROW.origin, install_spec=ROW.install_spec, path=ROW.path
    )

    assert fetch_row_index(row) is None
    assert requested == []


def test_an_example_links_to_its_graph_at_the_release(monkeypatch, tmp_path) -> None:
    fake_remote.serve_index(monkeypatch, tmp_path)
    index = fetch_row_index(ROW)
    assert index is not None

    assert example_url(index, "faces.haywire") == (
        "https://github.com/acme/repo/blob/v1.0.0/examples/haybale-remote/faces.haywire"
    )
