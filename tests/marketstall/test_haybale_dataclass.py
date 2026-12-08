"""Haybale dataclass — spec §14 rename of MarketplaceEntry, with new `os` field."""

from __future__ import annotations

import pytest


@pytest.mark.unit
def test_haybale_field_order_in_toml_fields() -> None:
    """Spec §2 sets the canonical order; `os` lives between tags and linked_libraries."""
    from haywire.core.library.haybale import Haybale

    fields = Haybale._TOML_FIELDS
    assert "os" in fields
    tags_idx = fields.index("tags")
    os_idx = fields.index("os")
    deps_idx = fields.index("linked_libraries")
    assert tags_idx < os_idx < deps_idx


@pytest.mark.unit
def test_requires_haywire_defaults_empty_and_round_trips():
    """`require` holds a FULL PEP 440 specifier, not a bare version —
    the author picks the operator. Absent means no declared requirement.
    """
    from haywire.core.library.haybale import Haybale

    bare = Haybale(name="haybale-foo", version="0.1.0")
    assert bare.require == ""
    assert "require" not in bare.to_dict()

    declared = Haybale(name="haybale-foo", version="0.1.0", require=">=0.0.31,<1.0.0")
    assert declared.to_dict()["require"] == ">=0.0.31,<1.0.0"


def test_authors_round_trip_as_table_array():
    from haywire.core.library.haybale import Haybale

    row = Haybale(
        name="haybale-x",
        version="1.0.0",
        authors=[("maybites", "https://maybites.ch"), ("cansik", "")],
    )
    d = row.to_dict()
    assert d["authors"] == [
        {"name": "maybites", "url": "https://maybites.ch"},
        {"name": "cansik"},
    ]


def test_parse_reads_authors_table_array():
    from haywire.core.marketstall.parsing import _parse_haybale_entry

    row = _parse_haybale_entry(
        {
            "name": "haybale-x",
            "version": "1.0.0",
            "authors": [
                {"name": "maybites", "url": "https://maybites.ch"},
                {"name": "cansik"},
            ],
        }
    )
    assert row.authors == [("maybites", "https://maybites.ch"), ("cansik", "")]


def test_parse_ignores_legacy_author_string():
    from haywire.core.marketstall.parsing import _parse_haybale_entry

    row = _parse_haybale_entry({"name": "haybale-x", "version": "1.0.0", "author": "maybites, cansik"})
    assert row.authors == []
    assert not hasattr(row, "author")


def test_parse_drops_nameless_author_entries():
    from haywire.core.marketstall.parsing import _parse_haybale_entry

    row = _parse_haybale_entry(
        {
            "name": "haybale-x",
            "version": "1.0.0",
            "authors": [{"url": "https://x.test"}, {"name": "ok"}, "junk"],
        }
    )
    assert row.authors == [("ok", "")]
