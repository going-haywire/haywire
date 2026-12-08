"""The haybale.toml reader: the splat contract, every raise, both derivations."""

from __future__ import annotations

from pathlib import Path

import pytest

from haywire.core.library.haybale_toml import (
    HAYBALE_TOML,
    HaybaleTomlError,
    module_of,
    read_haybale_toml,
)

_FULL = """\
name = "haybale-core"
version = "0.0.40"
label = "Core"
on_reload = "restart"
linked_libraries = ["haybale_studio", "haybale_graph_editor"]
"""


def _write(tmp_path: Path, body: str) -> Path:
    (tmp_path / HAYBALE_TOML).write_text(body)
    return tmp_path


# ── the splat contract ───────────────────────────────────────────────────────


@pytest.mark.unit
def test_reads_every_identity_field(tmp_path: Path) -> None:
    fields = read_haybale_toml(_write(tmp_path, _FULL))
    assert fields == {
        "name": "haybale-core",
        "version": "0.0.40",
        "label": "Core",
        "on_reload": "restart",
        "linked_libraries": ["haybale_studio", "haybale_graph_editor"],
    }


@pytest.mark.unit
def test_absent_keys_are_omitted_not_emptied(tmp_path: Path) -> None:
    """The splat contract: a caller updates defaults, so an absent key must not
    arrive as "" and clobber one.
    """
    fields = read_haybale_toml(_write(tmp_path, 'name = "haybale-core"\nversion = "0.0.40"\n'))
    assert fields == {"name": "haybale-core", "version": "0.0.40"}
    assert "label" not in fields
    assert "linked_libraries" not in fields


@pytest.mark.unit
def test_unknown_keys_are_ignored(tmp_path: Path) -> None:
    """The publishing coordinates are the marketstall row's business — they
    don't reach the identity, even though they live in the same file.
    """
    fields = read_haybale_toml(
        _write(
            tmp_path,
            'name = "haybale-core"\nversion = "0.0.40"\nexamples_path = "examples/"\nnotes = "NOTES.md"\n',
        )
    )
    assert fields == {"name": "haybale-core", "version": "0.0.40"}


# ── the raises ───────────────────────────────────────────────────────────────


@pytest.mark.unit
def test_malformed_toml_raises_with_the_path(tmp_path: Path) -> None:
    d = _write(tmp_path, 'name = "haybale-core"\nlabel = [unclosed\n')
    with pytest.raises(HaybaleTomlError) as exc:
        read_haybale_toml(d)
    assert HAYBALE_TOML in str(exc.value)


@pytest.mark.unit
def test_missing_name_raises(tmp_path: Path) -> None:
    with pytest.raises(HaybaleTomlError, match="name"):
        read_haybale_toml(_write(tmp_path, 'label = "Core"\n'))


# ── linked_libraries must be module-shaped ───────────────────────────────────


@pytest.mark.unit
@pytest.mark.parametrize("bad", ["haybale-studio", "haybale.studio", "haybale studio", "2cool"])
def test_non_module_linked_library_raises(tmp_path: Path, bad: str) -> None:
    """A hyphen yields the scope prefix "haybale-studio.", which matches no
    module — hot-reload then degrades silently. Reject it at read time.
    """
    d = _write(tmp_path, f'name = "haybale-core"\nlinked_libraries = ["{bad}"]\n')
    with pytest.raises(HaybaleTomlError):
        read_haybale_toml(d)


# ── lenient sibling ──────────────────────────────────────────────────────────


# ── derivations ──────────────────────────────────────────────────────────────


@pytest.mark.unit
@pytest.mark.parametrize(
    ("dist", "expected"),
    [
        ("haybale-core", "haybale_core"),
        ("haybale-image-tools", "haybale_image_tools"),
        ("haybale_core", "haybale_core"),
        ("haybale.core", "haybale_core"),
        # PEP 503 lowercases the distribution name; [project] name keeps its
        # case. replace("-", "_") alone yields haybale_TEST_A — a directory that
        # does not exist.
        ("haybale-TEST_A", "haybale_test_a"),
    ],
)
def test_module_of_normalises_separators_and_case(dist: str, expected: str) -> None:
    assert module_of(dist) == expected


@pytest.mark.unit
def test_module_of_matches_every_in_tree_haybale() -> None:
    """The derivation is only sound if it agrees with what is on disk."""
    import tomllib

    barn = Path(__file__).resolve().parents[3] / "barn"
    checked = 0
    for lib_dir in sorted(barn.glob("haybale-*")):
        pyproject = lib_dir / "pyproject.toml"
        if not pyproject.is_file():
            continue
        name = tomllib.loads(pyproject.read_text())["project"]["name"]
        assert (lib_dir / module_of(name) / "__init__.py").is_file(), (
            f"{name}: module_of() -> {module_of(name)!r}, which is not the package dir"
        )
        checked += 1
    assert checked >= 5, "expected several in-tree haybales to check against"


# ── reading at the point of use ──────────────────────────────────────────────


@pytest.mark.unit
def test_read_haybale_drops_wrong_typed_values(tmp_path):
    from haywire.core.library.haybale_toml import read_haybale

    row = read_haybale(
        _write(tmp_path, 'name = "haybale-core"\nlabel = 3\ntags = "nope"\nauthors = ["Alice"]\n')
    )
    assert row.label == ""
    assert row.tags == []
    assert row.authors == []


# ── writing ───────────────────────────────────────────────────────────────────


@pytest.mark.unit
def test_write_authors_round_trips_through_read_haybale(tmp_path: Path) -> None:
    from haywire.core.library.haybale_toml import read_haybale, write_haybale_fields

    d = _write(tmp_path, 'name = "haybale-core"\nlabel = "Core"\n')
    write_haybale_fields(d, {"authors": [("maybites", "https://maybites.ch"), ("cansik", "")]})

    written = (d / HAYBALE_TOML).read_text()
    assert '[[authors]]\nname = "maybites"\nurl = "https://maybites.ch"' in written
    assert '[[authors]]\nname = "cansik"\n' in written
    assert "url" not in written.split("cansik")[1]  # no url = "" for the url-less author

    assert read_haybale(d).authors == [("maybites", "https://maybites.ch"), ("cansik", "")]


@pytest.mark.unit
def test_write_authors_preserves_comments_elsewhere_in_the_file(tmp_path: Path) -> None:
    """Comment-preserving like every other field write_haybale_fields makes."""
    from haywire.core.library.haybale_toml import write_haybale_fields

    d = _write(tmp_path, '# hand-written note\nid = "core"\nlabel = "Core"\n')
    write_haybale_fields(d, {"authors": [("alice", "")]})

    assert "# hand-written note" in (d / HAYBALE_TOML).read_text()


# ── version is projected into pyproject.toml ─────────────────────────────────


@pytest.mark.unit
def test_sync_never_removes_the_pyproject_version(tmp_path):
    """`pip` reads version from pyproject and cannot read haybale.toml, so an
    absent declared version must leave the existing literal in place.
    """
    from haywire.core.publishing.generate import sync_pyproject_from_haybale

    module_dir = tmp_path / "haybale_alpha"
    module_dir.mkdir()
    (module_dir / "__init__.py").write_text("")
    _write(module_dir, 'name = "haybale-alpha"\ndescription = "d"\n')
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "haybale-alpha"\nversion = "1.2.3"\ndescription = "old"\n'
    )

    sync_pyproject_from_haybale(tmp_path)

    written = (tmp_path / "pyproject.toml").read_text()
    assert 'version = "1.2.3"' in written


# ─────────────────────────────────────────────────────────────────────────────
# Plain builtins out, always.
#
# read_toml() parses with tomlkit so a document can be written back with its
# comments intact. tomlkit's scalars SUBCLASS the builtins, so they satisfy
# every isinstance() guard on the way through — and then toml.dumps, which
# does not recognise the subclass, serializes a string as a sequence of its
# characters. Assert on `type(...) is str`; an isinstance assertion is green
# against the broken reader and proves nothing.
# ─────────────────────────────────────────────────────────────────────────────


@pytest.mark.unit
def test_read_haybale_toml_returns_exact_builtins(tmp_path: Path) -> None:
    fields = read_haybale_toml(_write(tmp_path, _FULL))

    assert type(fields["name"]) is str
    assert type(fields["version"]) is str
    assert type(fields["linked_libraries"]) is list
    assert all(type(v) is str for v in fields["linked_libraries"])


@pytest.mark.unit
def test_read_haybale_returns_exact_builtins(tmp_path: Path) -> None:
    from haywire.core.library.haybale_toml import read_haybale

    row = read_haybale(
        _write(
            tmp_path,
            _FULL + 'tags = ["vision"]\n\n[[authors]]\nname = "acme"\nurl = "https://acme.example"\n',
        )
    )

    assert type(row.name) is str
    assert type(row.version) is str
    assert all(type(v) is str for v in row.tags)
    assert all(type(n) is str and type(u) is str for n, u in row.authors)


@pytest.mark.unit
def test_read_raw_returns_exact_builtins(tmp_path: Path) -> None:
    """read_raw feeds the publisher, which writes its values with toml.dumps."""
    from haywire.core.library.haybale_toml import read_raw

    raw = read_raw(_write(tmp_path, _FULL + 'origin = "https://example.com/x"\n'))

    assert type(raw["name"]) is str
    assert type(raw["origin"]) is str
    assert all(type(v) is str for v in raw["linked_libraries"])
