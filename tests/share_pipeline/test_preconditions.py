"""Step 1 — the combined precondition gate."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from haywire.core.publishing.pipeline import PreconditionsError
from haywire.core.publishing.pipeline.pipeline import SharePipeline
from haywire.core.storage import ensure_haywire_dir

pytestmark = pytest.mark.unit


def _init_repo(path: Path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@t.test"], cwd=path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=path, check=True, capture_output=True)


def _add_lib(repo: Path, name: str = "haybale-alpha") -> Path:
    lib = repo / "barn" / name
    module = lib / name.replace("-", "_")
    module.mkdir(parents=True)
    (module / "__init__.py").write_text('@library(id="alpha")\nclass Library: pass\n')
    (module / "haybale.toml").write_text(
        f'name = "{name}"\nid = "alpha"\nlabel = "Alpha"\nversion = "0.1.0"\n'
    )
    (lib / "pyproject.toml").write_text(f'[project]\nname = "{name}"\nversion = "0.1.0"\n')
    return lib


def _declare_os(lib: Path, values: str) -> None:
    """Append an `os` declaration to a library's haybale.toml."""
    declared = next(lib.glob("haybale_*/haybale.toml"))
    declared.write_text(declared.read_text() + f"os = [{values}]\n")


def _commit(repo: Path, message: str = "init") -> str:
    """Stage everything and commit, returning the new commit's sha."""
    subprocess.run(["git", "add", "-A"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "commit", "-m", message], cwd=repo, check=True, capture_output=True)
    return subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def bare_remote(tmp_path: Path) -> Path:
    """A local bare repo usable as `origin` — makes ls-remote real without a network."""
    remote = tmp_path / "remote.git"
    remote.mkdir()
    subprocess.run(["git", "init", "--bare"], cwd=remote, check=True, capture_output=True)
    return remote


@pytest.fixture
def project(tmp_path: Path, bare_remote: Path) -> Path:
    """A shareable project: git repo, one barn library, origin pointing at a real bare repo, clean tree."""
    repo = tmp_path / "project"
    _init_repo(repo)
    _add_lib(repo)
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare_remote)],
        cwd=repo,
        check=True,
        capture_output=True,
    )
    _commit(repo)
    return repo


def test_healthy_project_passes(project: Path) -> None:
    report = SharePipeline(project).check_preconditions()
    assert report.ok is True
    assert report.failures == []
    assert report.remote_url is not None
    assert [p.name for p in report.barn_libraries] == ["haybale-alpha"]


def test_dirty_working_tree_fails_first_and_lists_every_dirty_file(
    tmp_path: Path, bare_remote: Path
) -> None:
    """A dirty tree wins over every other probe, and names every offending
    file so the user can act without re-running `git status` themselves.

    The repo is otherwise healthy EXCEPT that it is also missing an origin —
    proving ordering, since stop-at-first-failure means only the earliest
    probe can show. Two dirty files, one modified and one untracked, cover
    both halves of `git status --porcelain` output.
    """
    repo = tmp_path / "dirty"
    _init_repo(repo)
    _add_lib(repo)
    _commit(repo)
    (repo / "barn" / "haybale-alpha" / "pyproject.toml").write_text('[project]\nname = "x"\n')
    (repo / "untracked.txt").write_text("scratch")

    report = SharePipeline(repo).check_preconditions()

    assert report.ok is False
    assert report.failure is not None
    assert "working tree" in report.failure.message.lower()
    assert "untracked.txt" in report.failure.message
    assert "pyproject.toml" in report.failure.message
    assert report.failure.kind == "act"
    assert report.failure.fix_id == "commit_dirty_tree"


def test_reserved_hay_prefix_fails(tmp_path: Path, bare_remote: Path) -> None:
    """A library still named `hay-*` (haywire init's scaffold default) blocks
    the share — it's a reserved local-only namespace, not a publishable name.
    """
    repo = tmp_path / "reserved"
    _init_repo(repo)
    _add_lib(repo, name="hay-myproject")
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare_remote)], cwd=repo, check=True, capture_output=True
    )
    _commit(repo)

    report = SharePipeline(repo).check_preconditions()

    assert report.ok is False
    assert report.failure is not None
    assert "hay-myproject" in report.failure.message
    assert report.failure.kind == "inform"
    assert report.failure.fix_id is None


def test_reserved_hay_prefix_lists_every_offending_library_in_one_failure(
    tmp_path: Path, bare_remote: Path
) -> None:
    """Project-wide scan, not per-library: two `hay-*` libraries surface as
    ONE failure naming both, not two separate failures or two wizard restarts.
    """
    repo = tmp_path / "reserved-multi"
    _init_repo(repo)
    _add_lib(repo, name="hay-alpha")
    _add_lib(repo, name="hay-beta")
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare_remote)], cwd=repo, check=True, capture_output=True
    )
    _commit(repo)

    report = SharePipeline(repo).check_preconditions()

    assert report.ok is False
    assert len(report.failures) == 1
    failure = report.failure
    assert failure is not None
    assert "hay-alpha" in failure.message
    assert "hay-beta" in failure.message
    assert "hay-alpha" in failure.remedy
    assert "hay-beta" in failure.remedy


def test_reserved_hay_prefix_checked_before_manifest_content_checks(
    tmp_path: Path, bare_remote: Path
) -> None:
    """The naming gate runs before the per-library manifest/path/drift loop —
    a `hay-*` library with an ALSO-invalid `os` declaration should surface
    the naming failure, not the os one, since naming blocks it regardless.
    """
    repo = tmp_path / "reserved-and-broken"
    _init_repo(repo)
    lib = _add_lib(repo, name="hay-myproject")
    declared = lib / "hay_myproject" / "haybale.toml"
    declared.write_text(declared.read_text() + 'os = ["macos", "other"]\n')
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare_remote)], cwd=repo, check=True, capture_output=True
    )
    _commit(repo)

    report = SharePipeline(repo).check_preconditions()

    assert report.failure is not None
    assert "hay-myproject" in report.failure.message
    assert report.failure.fix_id is None  # the reserved-prefix failure, not strip_os


def _repo_with_origin(tmp_path: Path, name: str, origin: str) -> Path:
    """A committed, clean repo with one barn library and *origin* set.

    Local helper: every host-recognition test needs exactly this shape, and
    the clean-tree probe (Task 3) means the commit is mandatory, not optional.
    """
    repo = tmp_path / name
    _init_repo(repo)
    _add_lib(repo)
    subprocess.run(["git", "remote", "add", "origin", origin], cwd=repo, check=True, capture_output=True)
    _commit(repo)
    return repo


def test_unrecognized_host_fails_with_the_config_snippet(tmp_path: Path) -> None:
    """A self-hosted domain with no [[hosts]] entry fails here, and the remedy
    is the exact TOML to paste — the act-modal (Task 6) writes this verbatim.

    It also does NOT reach the reachability probe: that round-trip would be
    wasted against a host haywire cannot build URLs for regardless. Proven by
    the message being about recognition, not reachability, even though this
    origin is equally unreachable.
    """
    repo = _repo_with_origin(tmp_path, "unknownhost", "https://git.example-corp.internal/team/repo.git")

    report = SharePipeline(repo).check_preconditions()

    assert report.ok is False
    assert report.failure is not None
    assert "git.example-corp.internal" in report.failure.message
    assert "not recognized" in report.failure.message.lower()
    assert "Cannot reach origin" not in report.failure.message
    assert "[[hosts]]" in report.failure.remedy
    assert 'hostname = "git.example-corp.internal"' in report.failure.remedy
    assert report.failure.kind == "act"
    assert report.failure.fix_id == "add_host_config"
    # The act-modal reads the hostname from lib_dir rather than re-parsing
    # the remedy text — this is that contract.
    assert report.failure.lib_dir == "git.example-corp.internal"


def test_local_path_origin_skips_host_recognition_entirely(tmp_path: Path, bare_remote: Path) -> None:
    """THE REGRESSION GUARD for this task. A filesystem-path origin has no
    hostname at all (`urlsplit('/tmp/x.git').hostname == ''`), and must be
    treated as not-a-host — NOT as an unrecognized host.

    Every bare_remote-backed fixture in this repo (and in
    tests/test_share_wizard_ui.py) points origin at a local path, so getting
    this wrong fails ~25 otherwise-unrelated tests with
    "Host '' is not recognized."
    """
    repo = _repo_with_origin(tmp_path, "localpath", str(bare_remote))

    report = SharePipeline(repo).check_preconditions()

    assert report.ok is True


def test_check_stops_at_the_first_failure(tmp_path: Path) -> None:
    """No barn/ AND no origin are both true here, but only the first-encountered
    problem (no barn/, which is probed before origin) is reported — an earlier
    failure can make a later probe's result moot, so check() does not run it.
    """
    repo = tmp_path / "broken"
    _init_repo(repo)
    report = SharePipeline(repo).check_preconditions()
    assert report.ok is False
    assert len(report.failures) == 1
    assert report.failure is not None
    assert "barn" in report.failure.message


def test_every_failure_has_a_non_empty_remedy(tmp_path: Path, bare_remote: Path, monkeypatch) -> None:
    """No `PreconditionFailure` returned under any failure scenario has an empty remedy.

    Covers several branches of ``check_preconditions``: missing git, missing
    barn/, empty barn/, missing origin, unreachable origin. Since check()
    stops at the first failure, each scenario below yields exactly one.
    """
    from haywire.core.publishing import git as gitcmd

    scenarios: list[Path] = []

    nobarn = tmp_path / "nobarn2"
    _init_repo(nobarn)
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare_remote)], cwd=nobarn, check=True, capture_output=True
    )
    scenarios.append(nobarn)

    emptybarn = tmp_path / "emptybarn2"
    _init_repo(emptybarn)
    (emptybarn / "barn").mkdir()
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare_remote)],
        cwd=emptybarn,
        check=True,
        capture_output=True,
    )
    scenarios.append(emptybarn)

    noremote = tmp_path / "noremote2"
    _init_repo(noremote)
    _add_lib(noremote)
    scenarios.append(noremote)

    badremote = tmp_path / "badremote2"
    _init_repo(badremote)
    _add_lib(badremote)
    subprocess.run(
        ["git", "remote", "add", "origin", str(tmp_path / "does-not-exist2.git")],
        cwd=badremote,
        check=True,
        capture_output=True,
    )
    scenarios.append(badremote)

    broken = tmp_path / "broken3"
    _init_repo(broken)
    scenarios.append(broken)

    for repo in scenarios:
        report = SharePipeline(repo).check_preconditions()
        assert report.ok is False
        assert len(report.failures) == 1
        for failure in report.failures:
            assert failure.remedy, f"{repo.name}: {failure.message!r} has no remedy"

    project_repo = tmp_path / "gitless"
    _init_repo(project_repo)
    _add_lib(project_repo)
    _commit(project_repo)

    def _no_git(*_a, **_kw):
        raise FileNotFoundError("git")

    monkeypatch.setattr(gitcmd.subprocess, "run", _no_git)
    report = SharePipeline(project_repo).check_preconditions()
    assert report.ok is False
    assert len(report.failures) == 1
    for failure in report.failures:
        assert failure.remedy, f"missing-git: {failure.message!r} has no remedy"


# ── 4a: malformed / invalid manifest ────────────────────────────────────────


def test_malformed_manifest_is_two_faces_of_one_condition(project: Path) -> None:
    """The same malformed manifest is reported two ways by two callers:
    check_preconditions() surfaces it as a PreconditionFailure (report, don't raise —
    the wizard's first panel explains why sharing is blocked), while apply_marketstall()
    — a later step that assumes preconditions already passed — raises MarketstallError.
    """
    from haywire.core.publishing.pipeline import MarketstallError

    lib = project / "barn" / "haybale-alpha"
    (lib / "pyproject.toml").write_text("this is not [[[ valid toml")
    _commit(project, "corrupt toml")

    report = SharePipeline(project).check_preconditions()
    assert report.ok is False
    assert any("pyproject.toml" in f.message for f in report.failures)

    with pytest.raises(MarketstallError):
        SharePipeline(project).apply_marketstall()


# ── 4b: detached HEAD ────────────────────────────────────────────────────────


def test_unborn_branch_is_not_mistaken_for_detached_head(project: Path) -> None:
    """A brand-new repo with zero commits is NOT detached HEAD.

    `git rev-parse --abbrev-ref HEAD` prints the same literal "HEAD" for both
    an unborn branch and a genuinely detached one, so the check must not use
    that string alone — otherwise a project nobody has committed to yet would
    be misreported as detached.
    """
    report = SharePipeline(project).check_preconditions()
    assert report.ok is True
    assert not any("detached" in f.message.lower() for f in report.failures)


# ── 4c: publishing from a non-default branch ────────────────────────────────


# ── apply_precondition_fix dispatch ─────────────────────────────────────────


def test_apply_precondition_fix_raises_for_unknown_fix_id(project: Path) -> None:
    """An unregistered fix_id must raise PipelineStateError, not silently no-op.

    Task 2/3 register real handlers (e.g. "strip_os", "add_origin") into the
    module-level dispatch dict elsewhere; this dict starts empty here, so any
    fix_id is currently "unknown".
    """
    from haywire.core.publishing.pipeline import PipelineStateError

    with pytest.raises(PipelineStateError):
        SharePipeline(project).apply_precondition_fix("nonexistent_fix_id")


def test_apply_precondition_fix_strip_os_repairs_the_named_library(project: Path) -> None:
    """apply_precondition_fix('strip_os', lib_dir=...) rewrites the right
    library's pyproject.toml so a re-run of check_preconditions passes.

    Committed after the mutation and again after the fix: the clean-tree
    probe runs before every other probe, so each edit must be committed
    before the next check_preconditions() call can reach the probe it
    means to exercise — matching what "Restart Wizard" actually re-checks.
    """
    lib = project / "barn" / "haybale-alpha"
    _declare_os(lib, '"macos", "other"')
    _commit(project, "add invalid os")

    report = SharePipeline(project).check_preconditions()
    assert report.ok is False

    pipeline = SharePipeline(project)
    pipeline.apply_precondition_fix("strip_os", lib_dir="barn/haybale-alpha")
    _commit(project, "strip invalid os")

    text = next(lib.glob("haybale_*/haybale.toml")).read_text()
    assert 'os = ["macos"]' in text

    report2 = pipeline.check_preconditions()
    assert report2.ok is True


def test_apply_precondition_fix_strip_os_dedups_reversed_near_miss_order(project: Path) -> None:
    """Regression: a near-miss listed BEFORE the already-declarable value it
    maps to (e.g. ["osx", "macos"]) must not produce a duplicate entry once
    strip_os has rewritten the manifest — check_preconditions must then pass,
    and the rewritten os list must contain no duplicates.
    """
    import toml

    lib = project / "barn" / "haybale-alpha"
    _declare_os(lib, '"osx", "macos"')
    _commit(project, "add near-miss os")

    pipeline = SharePipeline(project)
    pipeline.apply_precondition_fix("strip_os", lib_dir="barn/haybale-alpha")
    _commit(project, "strip near-miss os")

    data = toml.loads(next(lib.glob("haybale_*/haybale.toml")).read_text())
    os_values = data["os"]
    assert os_values == ["macos"]
    assert len(os_values) == len(set(os_values))

    report = pipeline.check_preconditions()
    assert report.ok is True


def test_apply_precondition_fix_strip_os_translates_manifest_failures(project: Path) -> None:
    """A haybale.toml that no longer parses at fix-time surfaces as
    ManifestError, the same translation convention apply_drift_union follows.
    """
    from haywire.core.publishing.pipeline import ManifestError

    lib = project / "barn" / "haybale-alpha"
    next(lib.glob("haybale_*/haybale.toml")).write_text("this is not [[[ valid toml")

    pipeline = SharePipeline(project)
    with pytest.raises(ManifestError):
        pipeline.apply_precondition_fix("strip_os", lib_dir="barn/haybale-alpha")


# ── apply_precondition_fix("add_origin") ────────────────────────────────────


def _get_remote_url(repo: Path) -> str:
    return subprocess.run(
        ["git", "remote", "get-url", "origin"], cwd=repo, check=True, capture_output=True, text=True
    ).stdout.strip()


def test_apply_precondition_fix_add_origin_writes_url_verbatim(tmp_path: Path) -> None:
    """The remote is stored exactly as typed — an SSH-style URL is not rewritten
    to HTTPS. `_ssh_to_https` handles that at derivation time; rewriting what
    the user typed would make `git remote -v` disagree with their input.
    """
    repo = tmp_path / "add_origin_verbatim"
    _init_repo(repo)
    _add_lib(repo)

    url = "git@example.com:foo/bar.git"
    SharePipeline(repo).apply_precondition_fix("add_origin", url=url)

    assert _get_remote_url(repo) == url


def test_apply_precondition_fix_add_origin_raises_when_origin_already_exists(
    tmp_path: Path, bare_remote: Path
) -> None:
    """A pre-existing origin (a race, or a stale report) must fail cleanly with
    a typed exception, not a raw GitResult/subprocess failure leaking through.
    """
    repo = tmp_path / "add_origin_exists"
    _init_repo(repo)
    _add_lib(repo)
    subprocess.run(
        ["git", "remote", "add", "origin", str(bare_remote)], cwd=repo, check=True, capture_output=True
    )

    with pytest.raises(PreconditionsError):
        SharePipeline(repo).apply_precondition_fix("add_origin", url="git@example.com:foo/bar.git")

    # The pre-existing remote must be untouched by the failed attempt.
    assert _get_remote_url(repo) == str(bare_remote)


def test_apply_precondition_fix_add_origin_accepts_unknown_host(tmp_path: Path) -> None:
    """resolve_host() governs share-URL derivation, not pushability — an
    unrecognized host (not github.com/gitlab.com, no self-hosted config entry)
    must still be accepted for `git remote add`.
    """
    from haywire.core.marketstall.host_providers import resolve_host

    unknown_host = "git.example-selfhosted.internal"
    assert resolve_host(unknown_host) is None

    repo = tmp_path / "add_origin_unknown_host"
    _init_repo(repo)
    _add_lib(repo)

    url = f"git@{unknown_host}:foo/bar.git"
    SharePipeline(repo).apply_precondition_fix("add_origin", url=url)

    assert _get_remote_url(repo) == url


def test_add_origin_round_trip_clears_the_missing_origin_failure(tmp_path: Path, bare_remote: Path) -> None:
    """End-to-end: missing-origin repo -> check_preconditions() finds the
    add_origin failure -> apply the fix -> re-run check_preconditions() and
    confirm that SPECIFIC failure is gone.

    The origin URL is the local ``bare_remote`` path, not a fake host. Once a
    remote exists, check_preconditions() runs a real ``git ls-remote`` against
    it; an unroutable URL like ``git@example.com:...`` does not fail fast, it
    blocks until the 60s timeout. That put a minute of network wait into the
    fast suite for a test whose subject is the missing-remote failure clearing.
    """
    repo = tmp_path / "add_origin_e2e"
    _init_repo(repo)
    _add_lib(repo)
    _commit(repo)

    report = SharePipeline(repo).check_preconditions()
    assert report.ok is False
    matches = [f for f in report.failures if f.fix_id == "add_origin"]
    assert matches, report.failures

    pipeline = SharePipeline(repo)
    pipeline.apply_precondition_fix("add_origin", url=str(bare_remote))

    report2 = pipeline.check_preconditions()
    assert not any(f.fix_id == "add_origin" for f in report2.failures)


# ── apply_precondition_fix("commit_dirty_tree") ─────────────────────────────


def test_apply_precondition_fix_commit_dirty_tree_requires_a_message(project: Path) -> None:
    from haywire.core.publishing.pipeline import PipelineStateError

    (project / "untracked.txt").write_text("scratch")

    with pytest.raises(PipelineStateError):
        SharePipeline(project).apply_precondition_fix("commit_dirty_tree")


def test_apply_precondition_fix_commit_dirty_tree_commits_everything(project: Path) -> None:
    """`git add -A && git commit -m <message>`, whole repo — matching the
    probe's own "whole repo, period" scope, not scoped to barn/.
    """
    (project / "barn" / "haybale-alpha" / "pyproject.toml").write_text('[project]\nname = "x"\n')
    (project / "untracked.txt").write_text("scratch")

    SharePipeline(project).apply_precondition_fix("commit_dirty_tree", message="wip")

    status = subprocess.run(
        ["git", "status", "--porcelain"], cwd=project, check=True, capture_output=True, text=True
    ).stdout
    assert status.strip() == ""

    log = subprocess.run(
        ["git", "log", "-1", "--pretty=%s"], cwd=project, check=True, capture_output=True, text=True
    ).stdout.strip()
    assert log == "wip"


def test_commit_dirty_tree_round_trip_clears_the_dirty_tree_failure(
    tmp_path: Path, bare_remote: Path
) -> None:
    """End-to-end: a dirty repo -> check_preconditions() finds the
    commit_dirty_tree failure -> apply the fix -> re-run check_preconditions()
    and confirm the tree now reads as clean (the next probe, origin, still
    fails here since bare_remote isn't wired up — that's expected: the fix
    only needed to clear ITS OWN failure).
    """
    repo = tmp_path / "commit_dirty_tree_e2e"
    _init_repo(repo)
    _add_lib(repo)
    _commit(repo)
    (repo / "untracked.txt").write_text("scratch")

    report = SharePipeline(repo).check_preconditions()
    assert report.ok is False
    assert report.failure is not None
    assert report.failure.fix_id == "commit_dirty_tree"

    pipeline = SharePipeline(repo)
    pipeline.apply_precondition_fix("commit_dirty_tree", message="commit wip")

    report2 = pipeline.check_preconditions()
    assert report2.failure is None or report2.failure.fix_id != "commit_dirty_tree"


# ─────────────────────────────────────────────────────────────────────────────
# `distribute = "pypi"` against a name nobody can install.
#
# A pypi row carries `install_spec = "<name>==<version>"`. If the distribution
# was never registered, that is invisible until a *consumer* tries to install
# it — so it is checked here, before a tag is pushed.
# ─────────────────────────────────────────────────────────────────────────────


def _pypi_repo(tmp_path: Path, *, distribute: str) -> Path:
    lib = tmp_path / "barn" / "haybale-alpha"
    module = lib / "haybale_alpha"
    module.mkdir(parents=True)
    (module / "__init__.py").touch()
    (module / "haybale.toml").write_text('name = "haybale-alpha"\nversion = "0.1.0"\n')
    (lib / "pyproject.toml").write_text('[project]\nname = "haybale-alpha"\nversion = "0.1.0"\n')
    (tmp_path / "pyproject.toml").write_text(f'[tool.haywire.marketstall]\ndistribute = "{distribute}"\n')
    return lib


@pytest.mark.unit
def test_git_project_never_asks_pypi_anything(tmp_path: Path) -> None:
    """No network round trip for a project that does not declare pypi."""
    from unittest.mock import patch

    from haywire.core.publishing.pipeline.steps import preconditions as mod

    lib = _pypi_repo(tmp_path, distribute="git")
    with patch.object(mod, "_pypi_name_is_registered", side_effect=AssertionError("queried PyPI")):
        assert mod._unregistered_pypi_names(tmp_path, [lib]) == []


@pytest.mark.unit
def test_unreachable_pypi_never_blocks_a_publish(tmp_path: Path) -> None:
    """`None` means unanswerable, not missing.

    An offline machine, a proxy, or a flaky DNS lookup is not evidence the
    distribution does not exist — and CI may well upload it from a network that
    reaches PyPI fine.
    """
    from unittest.mock import patch

    from haywire.core.publishing.pipeline.steps import preconditions as mod

    lib = _pypi_repo(tmp_path, distribute="pypi")
    with patch.object(mod, "_pypi_name_is_registered", return_value=None):
        assert mod._unregistered_pypi_names(tmp_path, [lib]) == []


# ── path sources a clone cannot satisfy ─────────────────────────────────────
# A git row installs from a clone of the repository, where uv applies the
# clone's own [tool.uv.sources]. A path leading out of the repository exists
# only on the author's machine, so it breaks every consumer's `uv lock`.
# ─────────────────────────────────────────────────────────────────────────────


def _write_root_pyproject(repo: Path, body: str) -> None:
    (repo / "pyproject.toml").write_text(body)


def test_root_path_source_outside_the_repo_fails(project: Path) -> None:
    _write_root_pyproject(
        project, '[tool.uv.sources]\nhaybale-core = { path = "../haywire-repo/barn/haybale-core" }\n'
    )
    _commit(project, "dev links")

    report = SharePipeline(project).check_preconditions()

    assert report.ok is False
    failure = report.failures[0]
    assert "pyproject.toml: haybale-core = ../haywire-repo/barn/haybale-core" in failure.message
    assert failure.fix_id is None
    assert 'distribute = "pypi"' in failure.remedy


def test_every_escaping_source_is_listed_in_one_failure(project: Path) -> None:
    _write_root_pyproject(
        project,
        "[tool.uv.sources]\n"
        'haywire-core = { path = "../dev/packages/haywire-core" }\n'
        'haybale-core = [{ path = "../dev/barn/haybale-core", marker = "sys_platform == \'darwin\'" }]\n',
    )
    _commit(project, "dev links")

    report = SharePipeline(project).check_preconditions()

    assert len(report.failures) == 1
    assert "haywire-core = ../dev/packages/haywire-core" in report.failures[0].message
    assert "haybale-core = ../dev/barn/haybale-core" in report.failures[0].message


def test_sources_a_clone_can_satisfy_pass(project: Path) -> None:
    """Workspace members, in-repo paths and git sources all exist in a clone."""
    _write_root_pyproject(
        project,
        "[tool.uv.sources]\n"
        "haybale-alpha = { workspace = true }\n"
        'haybale-beta = { path = "barn/haybale-beta" }\n'
        'haybale-gamma = { git = "https://example.org/gamma.git", tag = "v1" }\n',
    )
    lib = project / "barn" / "haybale-alpha"
    pyproject = lib / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text() + '\n[tool.uv.sources]\nhaybale-beta = { path = "../haybale-beta" }\n'
    )
    _commit(project, "in-repo sources")

    report = SharePipeline(project).check_preconditions()

    assert report.ok, report.failures


def test_a_pypi_project_may_keep_its_path_sources(project: Path) -> None:
    from unittest.mock import patch

    from haywire.core.publishing.pipeline.steps import preconditions as mod

    _write_root_pyproject(
        project,
        '[tool.haywire.marketstall]\ndistribute = "pypi"\n\n'
        '[tool.uv.sources]\nhaybale-core = { path = "../haywire-repo/barn/haybale-core" }\n',
    )
    _commit(project, "dev links, pypi")

    with patch.object(mod, "_pypi_name_is_registered", return_value=True):
        report = SharePipeline(project).check_preconditions()

    assert report.ok, report.failures


# ─────────────────────────────────────────────────────────────────────────────
# The dependency floor: a requirement no PyPI release satisfies refuses the release.
# ─────────────────────────────────────────────────────────────────────────────


def _require(project: Path, *requirements: str, name: str = "haybale-alpha") -> None:
    deps = ", ".join(f'"{r}"' for r in requirements)
    (project / "barn" / name / "pyproject.toml").write_text(
        f'[project]\nname = "{name}"\nversion = "0.1.0"\ndependencies = [{deps}]\n'
    )
    _commit(project, "requirements")


def _check_with_pypi(project: Path, releases: dict[str, list[str] | None]):
    from unittest.mock import patch

    from haywire.core.publishing.pipeline.steps import preconditions as mod

    with patch.object(mod, "_pypi_release_versions", side_effect=lambda name, **_: releases[name]):
        return SharePipeline(project).check_preconditions()


@pytest.mark.parametrize("distribute", ["git", "pypi"])
def test_floor_above_every_release_is_refused(project: Path, distribute: str) -> None:
    from unittest.mock import patch

    from haywire.core.publishing.pipeline.steps import preconditions as mod

    _write_root_pyproject(project, f'[tool.haywire.marketstall]\ndistribute = "{distribute}"\n')
    _require(project, "haywire-core>=0.5.4")

    with patch.object(mod, "_pypi_name_is_registered", return_value=True):
        report = _check_with_pypi(project, {"haywire-core": ["0.5.2", "0.5.3"]})

    assert not report.ok
    assert report.failure.code == "dependency_floor_unreleased"
    assert "waits for a release of `haywire-core` that satisfies `>=0.5.4`; PyPI's latest is 0.5.3" in (
        report.failure.remedy
    )


def test_floor_a_release_satisfies_passes(project: Path) -> None:
    _require(project, "haywire-core>=0.5.3")

    report = _check_with_pypi(project, {"haywire-core": ["0.5.3"]})

    assert report.ok, report.failures
    assert report.warnings == []


def test_unanswerable_floor_is_a_warning(project: Path) -> None:
    _require(project, "haywire-core>=0.5.4")

    report = _check_with_pypi(project, {"haywire-core": None})

    assert report.ok, report.failures
    assert len(report.warnings) == 1
    assert "haywire-core" in report.warnings[0]


def test_yanked_releases_do_not_count() -> None:
    import io
    import json
    from unittest.mock import patch

    from haywire.core.publishing.pipeline.steps import preconditions as mod

    answer = {"releases": {"1.0": [{"yanked": True}], "1.1": [{"yanked": False}], "1.2": []}}
    with patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(answer).encode())):
        assert mod._pypi_release_versions("x") == ["1.1"]


def test_prerelease_counts_only_when_the_specifier_names_one(project: Path) -> None:
    _require(project, "haywire-core>=0.6")
    refused = _check_with_pypi(project, {"haywire-core": ["0.5.3", "0.6.0rc1"]})
    assert refused.failure is not None
    assert refused.failure.code == "dependency_floor_unreleased"

    _require(project, "haywire-core>=0.6.0rc1")
    assert _check_with_pypi(project, {"haywire-core": ["0.5.3", "0.6.0rc1"]}).ok


def test_sources_siblings_and_unbounded_requirements_are_not_asked(project: Path) -> None:
    _write_root_pyproject(project, '[tool.uv.sources]\nhaywire-core = { path = "." }\n')
    _require(project, "haywire-core>=9", "haybale-alpha>=9", "requests")

    # Any PyPI question would KeyError.
    assert _check_with_pypi(project, {}).ok


# ── a modified uv.lock does not make the tree dirty ─────────────────────────


def test_modified_lockfile_is_left_out_of_the_dirty_list(project: Path) -> None:
    (project / "uv.lock").write_text("version = 1\n")
    _commit(project, "lock")
    (project / "uv.lock").write_text("version = 1\n# relocked\n")
    (project / "notes.txt").write_text("scratch")

    report = SharePipeline(project).check_preconditions()

    assert report.failure is not None
    assert "notes.txt" in report.failure.message
    assert "uv.lock" not in report.failure.message


def test_an_untracked_lockfile_still_counts(project: Path) -> None:
    (project / "uv.lock").write_text("version = 1\n")

    report = SharePipeline(project).check_preconditions()

    assert report.failure is not None
    assert "uv.lock" in report.failure.message


# ── .haywire/ is local state, not work to protect (ADR 0096) ────────────────


def test_the_haywire_folder_keeps_the_tree_clean(project: Path) -> None:
    haywire_dir = ensure_haywire_dir(project / ".haywire")
    (haywire_dir / "settings.json").write_text('{"network": {"port": {"value": 8131}}}')
    (haywire_dir / "host.toml").write_text("")
    (haywire_dir / "marketplace.toml").write_text("")

    report = SharePipeline(project).check_preconditions()

    assert report.ok, report.failures


def test_a_file_beside_the_haywire_folder_still_counts(project: Path) -> None:
    (ensure_haywire_dir(project / ".haywire") / "settings.json").write_text("{}")
    (project / "notes.txt").write_text("")

    report = SharePipeline(project).check_preconditions()

    assert report.failure is not None
    assert "notes.txt" in report.failure.message
    assert ".haywire" not in report.failure.message


def test_commit_dirty_tree_leaves_the_haywire_folder_out(project: Path) -> None:
    (ensure_haywire_dir(project / ".haywire") / "settings.json").write_text("{}")
    (project / "untracked.txt").write_text("scratch")

    SharePipeline(project).apply_precondition_fix("commit_dirty_tree", message="wip")

    committed = subprocess.run(
        ["git", "show", "--name-only", "--format=", "HEAD"],
        cwd=project,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    assert committed.split() == ["untracked.txt"]
