from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from haywire.core.di import context as di_context
from haywire.core.di.context import get_workspace_root
from haywire_studio.packaging.docs.generate import (
    _coverage_exempt,
    _package_root,
    _pyproject_version,
    generate_all_docs,
    generate_docs,
)
from tests.conftest import _restore_ambient_di, _snapshot_ambient_di

_REPO = Path(__file__).resolve().parents[3]


def _copy_library(name: str, dest: Path) -> Path:
    """A copy of ``barn/<name>`` under ``dest``, without the files the generator writes.

    Never generate into the real tree: every worker of the run reads it, and the studio
    of this checkout watches it and reloads each file written there (#530).
    """
    copy = dest / name
    shutil.copytree(_REPO / "barn" / name, copy, ignore=shutil.ignore_patterns("__pycache__"))
    for module_dir in [d for d in copy.iterdir() if (d / "__init__.py").exists()]:
        for generated in (copy / "README.md", module_dir / "OVERVIEW.md", module_dir / "QUICKREF.md"):
            generated.unlink(missing_ok=True)
        shutil.rmtree(module_dir / "docs", ignore_errors=True)
    return copy


@pytest.fixture
def haybale_testing_copy(tmp_path: Path) -> Path:
    """A copy of ``barn/haybale-testing`` for the generator to write into, without its generated files."""
    return _copy_library("haybale-testing", tmp_path)


def _haywire_docs(
    library_copy: Path | list[Path], *args: str, check: bool = True
) -> subprocess.CompletedProcess:
    """Run ``haywire docs`` with each library copy importable ahead of its editable install.

    The generator writes where the loaded library's module lives, and the library is
    found by import, so only a process that imports the copy writes into it.
    """
    copies = library_copy if isinstance(library_copy, list) else [library_copy]
    path = os.pathsep.join(filter(None, [*map(str, copies), os.environ.get("PYTHONPATH")]))
    env = {**os.environ, "PYTHONPATH": path}
    result = subprocess.run(
        [sys.executable, "-m", "haywire_studio", "docs", *args],
        cwd=copies[0].parent,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if check:
        assert result.returncode == 0, result.stdout[-2000:] + result.stderr[-2000:]
    return result


def _ambient_workspace_root() -> Path | None:
    try:
        return get_workspace_root()
    except RuntimeError:  # not set
        return None


@pytest.fixture
def ambient_di_kept() -> Iterator[None]:
    """Put back the library system and injector a generation in this process makes ambient."""
    snap = _snapshot_ambient_di()
    yield
    _restore_ambient_di(snap)


@pytest.mark.integration
@pytest.mark.parametrize("root_before", ["unset", "set"])
def test_a_generation_boots_without_errors_and_puts_the_workspace_root_back(
    tmp_path, monkeypatch, caplog, ambient_di_kept, root_before
):
    """The docs boot enables every state, and those reading the workspace root raised without one (#758).

    A folder holding no library loads the whole library system and writes nothing. The root
    before the run, set or not, is the one after it: a root left set makes later code see an
    open project (#410).
    """
    before = tmp_path / "studio" if root_before == "set" else None
    monkeypatch.setattr(di_context, "_workspace_root", before)
    empty = tmp_path / "empty"
    empty.mkdir()

    with caplog.at_level(logging.ERROR):
        assert generate_all_docs(str(empty)) == {}

    assert [r.getMessage() for r in caplog.records if r.levelno >= logging.ERROR] == []
    assert _ambient_workspace_root() == before


@pytest.mark.integration
def test_a_refused_folder_puts_the_workspace_root_back(tmp_path, monkeypatch, ambient_di_kept):
    """A generation that raises leaves the root it found, not the folder it was refused (#758)."""
    before = tmp_path / "studio"
    monkeypatch.setattr(di_context, "_workspace_root", before)

    with pytest.raises(ValueError, match=re.escape(str(tmp_path.resolve()))):
        generate_docs(str(tmp_path))

    assert _ambient_workspace_root() == before


@pytest.mark.integration
def test_generate_writes_expected_files(haybale_testing_copy):
    _haywire_docs(haybale_testing_copy, str(haybale_testing_copy))

    module_dir = haybale_testing_copy / "haybale_testing"
    assert (module_dir / "OVERVIEW.md").exists()
    assert (module_dir / "QUICKREF.md").exists()
    assert any((module_dir / "docs").glob("*.md"))
    assert (haybale_testing_copy / "README.md").exists()


@pytest.mark.integration
@pytest.mark.parametrize(
    ("declared", "page"),
    [('notes = "OTHER.md"\n', "OTHER.md"), ("", "NOTES.md")],
    ids=["declared", "undeclared"],
)
def test_the_notes_page_haybale_toml_names_reaches_the_overview_and_the_readme(
    haybale_testing_copy, declared, page
):
    """``notes`` in ``haybale.toml`` names the notes page; without it the page is ``NOTES.md`` (#331)."""
    module_dir = haybale_testing_copy / "haybale_testing"
    toml_path = module_dir / "haybale.toml"
    toml_path.write_text(declared + toml_path.read_text(encoding="utf-8"), encoding="utf-8")
    (module_dir / "OTHER.md").write_text("Intro from OTHER.\n", encoding="utf-8")
    (module_dir / "NOTES.md").write_text("Intro from NOTES.\n", encoding="utf-8")
    unused = "NOTES.md" if page == "OTHER.md" else "OTHER.md"
    used_text = (module_dir / page).read_text(encoding="utf-8").strip()
    unused_text = (module_dir / unused).read_text(encoding="utf-8").strip()

    _haywire_docs(haybale_testing_copy, str(haybale_testing_copy))

    for generated in (module_dir / "OVERVIEW.md", haybale_testing_copy / "README.md"):
        text = generated.read_text(encoding="utf-8")
        assert used_text in text, generated.name
        assert unused_text not in text, generated.name


def test_package_root_package_layout(tmp_path):
    lib = tmp_path / "haybale-x"
    module = lib / "haybale_x"
    module.mkdir(parents=True)
    (lib / "pyproject.toml").write_text("")
    assert _package_root(module) == lib


def test_package_root_flat_layout(tmp_path):
    lib = tmp_path / "haybale_x"
    lib.mkdir()
    (lib / "pyproject.toml").write_text("")
    assert _package_root(lib) == lib


def test_package_root_none_for_baked_in_library(tmp_path):
    """A module with no pyproject at or above it (e.g. builtin inside core)
    has no own package root — README is skipped, in-wheel docs still written.
    """
    module = tmp_path / "pkg" / "sub" / "builtin"
    module.mkdir(parents=True)
    assert _package_root(module) is None


def test_pyproject_version_read_from_package_root(tmp_path):
    """The docs version comes from SOURCE, not from the installed dist-info.

    Libraries commonly declare version=importlib.metadata.version(...), which
    an editable install leaves stale after a bump — the pyproject is the one
    place that is correct the instant write_barn_versions() runs.
    """
    lib = tmp_path / "haybale-x"
    module = lib / "haybale_x"
    module.mkdir(parents=True)
    (lib / "pyproject.toml").write_text('[project]\nname = "haybale-x"\nversion = "1.2.3"\n')
    assert _pyproject_version(module) == "1.2.3"


def test_pyproject_version_none_without_a_package_root(tmp_path):
    """A baked-in library (builtin inside core) has no pyproject to read."""
    module = tmp_path / "pkg" / "sub" / "builtin"
    module.mkdir(parents=True)
    assert _pyproject_version(module) is None


def test_pyproject_version_none_when_no_version_line(tmp_path):
    """No version line → None, leaving the caller on its existing fallback
    rather than inventing one.
    """
    lib = tmp_path / "haybale-x"
    module = lib / "haybale_x"
    module.mkdir(parents=True)
    (lib / "pyproject.toml").write_text('[project]\nname = "haybale-x"\n')
    assert _pyproject_version(module) is None


def test_pyproject_version_ignores_dependency_version_pins(tmp_path):
    """Only the top-level [project] version line counts — a `version` inside a
    dependency spec or another table must not be mistaken for the library's.
    """
    lib = tmp_path / "haybale-x"
    module = lib / "haybale_x"
    module.mkdir(parents=True)
    (lib / "pyproject.toml").write_text(
        '[project]\nname = "haybale-x"\nversion = "2.0.0"\n\n[tool.other]\n    version = "9.9.9"\n'
    )
    assert _pyproject_version(module) == "2.0.0"


@pytest.mark.integration
def test_generate_renders_explicit_version_over_declared(haybale_testing_copy):
    """An explicit version wins over the library's declared one.

    This is the share pipeline's path: it passes the version it just bumped
    to, so QUICKREF cannot contradict the tag and install_spec published
    alongside it.
    """
    _haywire_docs(haybale_testing_copy, "--version", "9.8.7", str(haybale_testing_copy))

    quickref = (haybale_testing_copy / "haybale_testing" / "QUICKREF.md").read_text()
    assert "(v9.8.7)" in quickref


@pytest.mark.integration
def test_generate_prunes_orphan_component_docs(haybale_testing_copy):
    """A stale docs/<key>.md for a component that no longer exists is removed
    on regeneration (renamed/deleted components must not leave orphans).
    """
    docs_dir = haybale_testing_copy / "haybale_testing" / "docs"
    docs_dir.mkdir()
    orphan = docs_dir / "testing.node.GhostRenamedNode.md"
    orphan.write_text("stale doc for a component that no longer exists")

    _haywire_docs(haybale_testing_copy, str(haybale_testing_copy))

    assert not orphan.exists()  # pruned
    assert any(docs_dir.glob("*.md"))  # real component docs still written


@pytest.mark.integration
def test_generate_all_docs_scoped_to_one_library(haybale_testing_copy, tmp_path):
    """Pointing --all at a single library dir generates only that library."""
    report = tmp_path / "coverage.json"

    _haywire_docs(haybale_testing_copy, "--all", "--json", str(report), str(haybale_testing_copy))

    assert set(json.loads(report.read_text())) == {"haybale-testing"}
    assert (haybale_testing_copy / "haybale_testing" / "QUICKREF.md").exists()


_MISNAMED = """from haywire.api import BaseNode, NodeType, node


@node(label="Misnamed Probe", node_type=NodeType.CONTROL)
class MisnamedProbe(BaseNode):
    def init(self):
        pass

    def worker(self, context):
        return None
"""


@pytest.mark.integration
def test_an_exempt_library_reports_its_naming_lines_but_no_coverage_gaps(tmp_path):
    """``[tool.haywire.docs].coverage_exempt`` in the repository's pyproject spares a library its gaps only.

    The exempt library is a copy of ``haybale-TEST_A`` given a node that breaks rule N1 (its class
    does not end in ``Node``) and has no docstring; ``haybale-testing``, not exempt, keeps its gaps.
    """
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "pyproject.toml").write_text('[tool.haywire.docs]\ncoverage_exempt = ["haybale-TEST_A"]\n')
    exempt = _copy_library("haybale-TEST_A", repo)
    (exempt / "haybale_test_a" / "nodes" / "misnamed_probe.py").write_text(_MISNAMED)
    testing = _copy_library("haybale-testing", repo)
    report = tmp_path / "coverage.json"

    _haywire_docs([testing, exempt], "--all", "--json", str(report), str(repo))

    lines = json.loads(report.read_text())
    assert lines["haybale-TEST_A"]
    assert all(": naming: " in line for line in lines["haybale-TEST_A"])
    assert any(line.startswith("haybale-TEST_A:node:MisnamedProbe") for line in lines["haybale-TEST_A"])
    assert any(": naming: " not in line for line in lines["haybale-testing"])


@pytest.mark.integration
def test_a_folder_holding_several_libraries_is_refused_and_nothing_is_written(tmp_path):
    """Picking whichever library came first would write the wrong one's docs (``_library_id_for_path``).

    A repository root holds several libraries, and a package of its own (here ``tests``).
    """
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "__init__.py").write_text("")
    copies = [_copy_library(name, repo) for name in ("haybale-testing", "haybale-TEST_A")]

    result = _haywire_docs(copies, str(repo), check=False)

    assert result.returncode == 1
    assert not list(repo.rglob("QUICKREF.md"))


@pytest.mark.integration
def test_naming_the_module_folder_generates_the_librarys_docs(haybale_testing_copy):
    """The folder ``__init__.py`` is in is the library's own folder: the exact match."""
    module_dir = haybale_testing_copy / "haybale_testing"

    _haywire_docs(haybale_testing_copy, str(module_dir))

    assert (module_dir / "QUICKREF.md").exists()
    assert (haybale_testing_copy / "README.md").exists()


@pytest.mark.integration
def test_naming_a_folder_inside_the_library_generates_the_librarys_docs_in_its_module_folder(
    haybale_testing_copy,
):
    """A path inside a library stands for the library, not for the folder named (#587).

    ``nodes/`` is a package of its own, which the generator once took for the library's module.
    """
    module_dir = haybale_testing_copy / "haybale_testing"
    nested = module_dir / "nodes"

    _haywire_docs(haybale_testing_copy, str(nested))

    assert (module_dir / "OVERVIEW.md").exists()
    assert (module_dir / "QUICKREF.md").exists()
    assert any((module_dir / "docs").glob("*.md"))
    assert (haybale_testing_copy / "README.md").exists()
    assert not [p.name for p in nested.iterdir() if p.name in {"OVERVIEW.md", "QUICKREF.md", "docs"}]


def test_coverage_exempt_reads_repo_pyproject(tmp_path):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.haywire.docs]\ncoverage_exempt = ["haybale-testing", "haybale-TEST_A"]\n'
    )
    assert _coverage_exempt(tmp_path) == {"haybale-testing", "haybale-TEST_A"}


def test_coverage_exempt_is_empty_without_declaration(tmp_path):
    assert _coverage_exempt(tmp_path) == frozenset()  # no pyproject.toml
    (tmp_path / "pyproject.toml").write_text("not = [valid toml")
    assert _coverage_exempt(tmp_path) == frozenset()
    (tmp_path / "pyproject.toml").write_text('[tool.haywire.docs]\ncoverage_exempt = "haybale-testing"\n')
    assert _coverage_exempt(tmp_path) == frozenset()


def test_repo_declares_test_fixtures_coverage_exempt():
    assert {"haybale-testing", "haybale-TEST_A"} <= _coverage_exempt(_REPO)


@pytest.mark.integration
def test_generate_writes_an_index_the_studio_reads(haybale_testing_copy):
    """A pooled inlet is indexed as declared and by the type it wires by, its element type (#489)."""
    from haywire.core.library.index import LibraryIndex

    _haywire_docs(haybale_testing_copy, str(haybale_testing_copy))

    module_dir = haybale_testing_copy / "haybale_testing"
    ports = LibraryIndex().ports("haybale-testing:node:EdgeLinkProbeNode", module_dir)
    assert ports is not None
    pooled = next(p for p in ports if p.id == "pooled_int_inlet")
    assert pooled.direction == "inlet"
    assert pooled.type == ("haybale-core:type:POOLED", "haybale-testing:type:TEST_INT")
    assert pooled.data_type == ("haybale-testing:type:TEST_INT",)
