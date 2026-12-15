"""The overview of a library that is not installed is its generated OVERVIEW.md (#523).

Its notes page sits beside the overview, never in its place (#527).

A PyPI row names its release tag and folder (``ref``, ``path``, #506), so the file is read
from the repository at that release; the network is the only double (``fake_remote``).
"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest

from tests.marketstall import fake_remote
from tests.marketstall.fake_remote import ROW

OVERVIEW_URL = (
    "https://raw.githubusercontent.com/acme/repo/v1.0.0/libs/haybale-remote/haybale_remote/OVERVIEW.md"
)
NOTES_URL = "https://raw.githubusercontent.com/acme/repo/v1.0.0/libs/haybale-remote/haybale_remote/NOTES.md"
PYPI_URL = "https://pypi.org/pypi/haybale-remote/json"


def _state():
    from haybale_marketplace.states.marketplace_state import MarketplaceState

    return MarketplaceState()


@pytest.mark.anyio
async def test_a_pypi_row_reads_its_overview_at_its_release(monkeypatch, tmp_path) -> None:
    fake_remote.serve(monkeypatch, tmp_path, {OVERVIEW_URL: "# Remote"})

    assert await _state().fetch_overview(ROW) == "# Remote"


@pytest.mark.anyio
async def test_a_declared_notes_page_does_not_replace_the_overview(monkeypatch, tmp_path) -> None:
    """`notes` is the author's page beside the generated overview, never in its place."""
    fake_remote.serve(monkeypatch, tmp_path, {OVERVIEW_URL: "# Remote", NOTES_URL: "# Notes"})

    assert await _state().fetch_overview(replace(ROW, notes="NOTES.md")) == "# Remote"


@pytest.mark.anyio
async def test_a_pypi_row_without_a_release_folder_falls_back_to_its_description(
    monkeypatch, tmp_path
) -> None:
    """A row from a feed written before #506 names no ``ref`` or ``path``."""
    fake_remote.serve(
        monkeypatch, tmp_path, {PYPI_URL: json.dumps({"info": {"description": "# From PyPI"}})}
    )

    assert await _state().fetch_overview(replace(ROW, ref="", path="")) == "# From PyPI"


@pytest.mark.anyio
async def test_a_declared_notes_page_is_read_at_the_release(monkeypatch, tmp_path) -> None:
    """The Notes tab of a library not installed reads the page beside its OVERVIEW.md (#527)."""
    fake_remote.serve(monkeypatch, tmp_path, {OVERVIEW_URL: "# Remote", NOTES_URL: "# Notes"})

    assert await _state().fetch_notes(replace(ROW, notes="NOTES.md")) == "# Notes"


@pytest.mark.anyio
async def test_a_row_without_notes_has_no_notes_page(monkeypatch, tmp_path) -> None:
    """Without the key nothing is guessed, even when a NOTES.md exists at the release."""
    requested = fake_remote.serve(monkeypatch, tmp_path, {NOTES_URL: "# Notes"})

    assert await _state().fetch_notes(ROW) is None
    assert requested == []


@pytest.mark.anyio
async def test_a_notes_page_missing_at_the_release_is_none(monkeypatch, tmp_path) -> None:
    fake_remote.serve(monkeypatch, tmp_path, {OVERVIEW_URL: "# Remote"})

    assert await _state().fetch_notes(replace(ROW, notes="NOTES.md")) is None
