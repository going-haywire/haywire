"""A PyPI row's overview is read from its pinned release's wheel (#523).

A PyPI row's ``install_spec`` is ``haybale-x==<ver>``: no git URL, so no raw
file to fetch. The page comes from the wheel PyPI lists for that version, with
the PyPI description as the last fallback. The network is the only double: a
wheel zip is built here and served, with PyPI's JSON, by the stubbed opener.
"""

from __future__ import annotations

import io
import json
import zipfile

import pytest

from haywire.core.library.haybale import Haybale
from haywire.core.marketstall import cache as cache_mod

WHEEL_URL = "https://files.example/haybale_x-1.2.0-py3-none-any.whl"
RELEASE_URL = "https://pypi.org/pypi/haybale-x/1.2.0/json"
LATEST_URL = "https://pypi.org/pypi/haybale-x/json"


def _wheel(files: dict[str, str]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, text in files.items():
            zf.writestr(name, text)
    return buf.getvalue()


class _Resp:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _Resp:
        return self

    def __exit__(self, *a: object) -> None:
        return None


def _serve(monkeypatch, wheel_files: dict[str, str]) -> None:
    """Serve PyPI's JSON and a wheel holding *wheel_files*."""
    release = {
        "urls": [
            {"packagetype": "sdist", "url": "https://files.example/haybale_x-1.2.0.tar.gz"},
            {"packagetype": "bdist_wheel", "url": WHEEL_URL},
        ]
    }
    bodies = {
        RELEASE_URL: json.dumps(release).encode(),
        LATEST_URL: json.dumps({"info": {"description": "# From the description"}}).encode(),
        WHEEL_URL: _wheel(wheel_files),
    }

    def fake_urlopen(url, *, timeout):
        if url not in bodies:
            raise OSError(f"no route to {url}")
        return _Resp(bodies[url])

    monkeypatch.setattr(cache_mod, "_urlopen", fake_urlopen)


def _pypi_row(notes: str = "") -> Haybale:
    return Haybale(
        name="haybale-x",
        version="1.2.0",
        source="pypi",
        install_spec="haybale-x==1.2.0",
        notes=notes,
    )


def _state():
    from haybale_marketplace.states.marketplace_state import MarketplaceState

    return MarketplaceState()


@pytest.mark.anyio
async def test_a_pypi_row_reads_overview_from_the_wheel(tmp_path, monkeypatch):
    _serve(monkeypatch, {"haybale_x/OVERVIEW.md": "# Overview"})
    text = await _state().fetch_overview(_pypi_row(), cache_dir=tmp_path)
    assert text == "# Overview"


@pytest.mark.anyio
async def test_a_declared_notes_page_does_not_replace_the_overview(tmp_path, monkeypatch):
    """`notes` is the author's page beside the generated overview, never in its place."""
    _serve(monkeypatch, {"haybale_x/NOTES.md": "# Notes", "haybale_x/OVERVIEW.md": "# Overview"})
    text = await _state().fetch_overview(_pypi_row(notes="NOTES.md"), cache_dir=tmp_path)
    assert text == "# Overview"


@pytest.mark.anyio
async def test_a_wheel_without_the_page_falls_back_to_the_description(tmp_path, monkeypatch):
    _serve(monkeypatch, {"haybale_x/__init__.py": ""})
    text = await _state().fetch_overview(_pypi_row(), cache_dir=tmp_path)
    assert text == "# From the description"


@pytest.mark.anyio
async def test_a_wheel_overview_once_fetched_is_served_offline(tmp_path, monkeypatch):
    """The acceptance of #523: the overview works offline once fetched."""
    _serve(monkeypatch, {"haybale_x/OVERVIEW.md": "# Overview"})
    await _state().fetch_overview(_pypi_row(), cache_dir=tmp_path)

    def offline(url, *, timeout):
        raise OSError("network down")

    monkeypatch.setattr(cache_mod, "_urlopen", offline)
    text = await _state().fetch_overview(_pypi_row(), cache_dir=tmp_path)
    assert text == "# Overview"
