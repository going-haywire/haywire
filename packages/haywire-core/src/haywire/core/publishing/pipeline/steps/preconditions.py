"""Step 1 — the combined precondition gate."""

from __future__ import annotations

import os
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple
from urllib.parse import urlsplit

import toml
from packaging.requirements import InvalidRequirement, Requirement
from packaging.utils import canonicalize_name
from packaging.version import InvalidVersion, Version

from haywire.core.library.dep_detect import find_module_dir
from haywire.core.library.examples import (
    allowed_libraries,
    default_examples_path,
    example_problems,
    examples_folder,
    scan_examples,
)
from haywire.core.library.haybale_toml import HAYBALE_TOML, read_raw
from haywire.core.marketstall.host_providers import resolve_host, ssh_to_https
from haywire.core.publishing.generate import pyproject_drift
from haywire.core.publishing.git import git, git_remote
from haywire.core.publishing.manifest.errors import InvalidOsDeclarationError, ManifestReadError
from haywire.core.publishing.manifest.os_field import describe_os_fix, invalid_os_values
from haywire.core.publishing.manifest.reader import read_manifest
from haywire.core.publishing.pipeline.results import PreconditionFailure, PreconditionsReport
from haywire.core.publishing.pipeline.steps import release_state

if TYPE_CHECKING:
    from haywire.core.publishing.pipeline.pipeline import SharePipeline

GIT_INSTALL_HINT = (
    "macOS (Homebrew):  brew install git\n"
    "Ubuntu/Debian:     sudo apt-get install git\n"
    "Windows:           https://git-scm.com/download/win"
)

_NO_REMOTE_HINT = "git remote add origin <your-repo-url>\ngit push -u origin <branch-name>"

#: `haywire init` scaffolds project-local libraries under this prefix by
#: default (see `_lib_basename` in haywire_studio/init.py) — a reserved
#: namespace for local-only work, per haybale-canon.md, *Names*. Renaming off it
#: is a whole-project rewrite (registry keys, saved graphs) that cannot run
#: alongside a live studio, so `haywire rename` is a separate, studio-stopped
#: CLI rather than an in-wizard fix — see RENAME_GUIDE_URL below.
_RESERVED_LOCAL_PREFIX = "hay-"

#: Published copy of docs/guides/rename-library.md, in the newest release's
#: version of the site (``latest/``). Restated here (not read
#: from mkdocs.yml) because this runs in an installed venv with no docs/ —
#: see SHARING_GUIDE_URL below for the identical reasoning, and
#: test_sharing_guide_url_matches_the_published_site's sibling test for the
#: drift guard that keeps this copy honest.
RENAME_GUIDE_URL = "https://going-haywire.github.io/haywire/docs/latest/guides/rename-library/"


#: How deep to look for a misplaced project root. Two levels covers the shapes
#: that actually occur — `<repo>/<project>/` and `<repo>/projects/<project>/` —
#: without walking a whole repository on every preflight.
_NESTED_PROJECT_SEARCH_DEPTH = 2


def _is_modified_lockfile(status_line: str) -> bool:
    """Whether a ``git status --porcelain`` line reports a tracked ``uv.lock`` as modified."""
    return status_line[:2].strip() == "M" and status_line[3:].strip() == "uv.lock"


def _has_haywire_dir_below(repo_root: Path) -> bool:
    """True when a `.haywire/` exists below the git root but not at it.

    That shape means the git root and the project root are different
    directories, which silently redirects every declared path for consumers.
    """
    for depth in range(1, _NESTED_PROJECT_SEARCH_DEPTH + 1):
        pattern = "/".join(["*"] * depth) + "/.haywire"
        if any(match.is_dir() for match in repo_root.glob(pattern)):
            return True
    return False


def _reserved_prefix_failure(offenders: list[tuple[Path, str]]) -> PreconditionFailure:
    """The combined failure for every `hay-*` library found.

    Stop-at-first still applies at the report level — this is one failure, not one per
    library. See `_RESERVED_LOCAL_PREFIX`.

    Suggests a ready-to-run `haywire rename` command per library, replacing
    the reserved prefix with the conventional `haybale-` one — the same
    stripping `haywire init` itself does in reverse. The user can still type
    a different target name; `haywire rename` takes it verbatim either way.
    """
    listed = "\n".join(f"  {rel_lib_dir} (name = {name!r})" for rel_lib_dir, name in offenders)
    commands = "\n".join(
        f"  uv run haywire rename {name} haybale-{name.removeprefix(_RESERVED_LOCAL_PREFIX)}"
        for _rel_lib_dir, name in offenders
    )
    return PreconditionFailure(
        message=(
            f"The following librar{'y is' if len(offenders) == 1 else 'ies are'} still named "
            f"under the reserved `{_RESERVED_LOCAL_PREFIX}` prefix:\n{listed}"
        ),
        remedy=(
            f"`{_RESERVED_LOCAL_PREFIX}` is reserved for local-only libraries scaffolded by "
            "`haywire init` — it cannot be published. Stop the studio and rename each library "
            f"before sharing:\n\n{commands}\n\n"
            "Renaming rewrites the library's identity everywhere it's stamped — registry keys, "
            "saved graphs, dependents — which is why it runs as its own studio-stopped CLI step "
            "rather than an in-wizard fix."
        ),
        doc_url=RENAME_GUIDE_URL,
        doc_label="Renaming a library",
        human_only=True,
    )


def _path_candidates(project_root: Path, field: str) -> list[str]:
    """Directories a declared path could plausibly have meant.

    Offered rather than typed: the wizard shows what is actually on disk, so a
    repair cannot introduce a second wrong value. Deliberately shallow — a full
    walk of a project would offer hundreds of irrelevant directories.
    """
    wanted = "examples" if field == "examples_path" else "tests"
    found = [
        f"{entry.relative_to(project_root)}/"
        for entry in sorted(project_root.glob(f"*/{wanted}"))
        if entry.is_dir()
    ]
    root_level = project_root / wanted
    if root_level.is_dir():
        found.insert(0, f"{wanted}/")
    return found


def _examples_failure(
    repo_root: Path, lib_dir: Path, module_dir: Path | None, declared: dict, rel_lib_dir: Path
) -> PreconditionFailure | None:
    """Why the library's examples cannot be published, or ``None``.

    A library whose ``examples/<name>/`` folder exists declares it as ``examples_path``,
    and each of its examples places only nodes of the library and its dependencies and
    refers only to files that travel with it (see ``example_problems``).
    """
    if module_dir is None:
        return None
    name = str(declared.get("name") or lib_dir.name)
    own = default_examples_path(name)
    if (repo_root / own).is_dir() and declared.get("examples_path") != own:
        return PreconditionFailure(
            message=f"{rel_lib_dir} has examples in {own}, but its examples_path does not name the folder.",
            remedy=f"Set examples_path = {own!r} in its {HAYBALE_TOML}.",
            kind="act",
            fix_id="use_library_examples_folder",
            fix_label=f"Set examples_path to {own}",
            lib_dir=str(rel_lib_dir),
        )
    folder = examples_folder(repo_root, module_dir, name)
    if folder is None:
        return None
    graphs, _files, problems = scan_examples(folder)
    allowed = allowed_libraries(name, lib_dir)
    for graph in graphs:
        problems.extend(example_problems(graph, name, allowed, folder))
    if not problems:
        return None
    return PreconditionFailure(
        message=f"{rel_lib_dir}'s examples would not work where it is installed: " + "; ".join(problems),
        remedy=(
            "An example may place only nodes of its library and of the libraries it depends on, "
            "and keep its files in its library's folder of the Examples volume. Fix the examples, "
            "or add the missing dependency."
        ),
        lib_dir=str(rel_lib_dir),
    )


def check(pipeline: SharePipeline) -> PreconditionsReport:
    """Verify everything needed to publish. Stops at the FIRST failure.

    Reports rather than raises so the wizard's first panel can explain why
    a workspace cannot be shared. The menu item is always enabled — a
    disabled one cannot carry a tooltip, since the design guide's disabled
    state includes ``pointer-events: none`` (design-guide.md:725).

    Stop-at-first-failure (not collect-all): an earlier failure can make a
    later probe's result moot or misleading — a dirty working tree means
    nothing else matters until it's clean; an unreachable-because-nonexistent
    origin makes the reachability round-trip wasted; an unrecognized host
    makes the reachability probe against it wasted too. Each probe below
    returns immediately once it finds a problem, so ``PreconditionsReport``
    never carries more than one failure. The wizard exits to a remedy modal
    on any failure and the user restarts it after fixing what's reported —
    cheap enough that this costs nothing (see the Share Wizard Preflight
    Gate plan, 2026-08-05).

    The remote reachability check is ``git ls-remote --symref origin
    HEAD``: it exercises the exact credential path ``git push`` uses, so
    an auth failure surfaces here rather than after a commit and tag
    already exist. ``--symref`` narrows the round-trip to one ref instead
    of every ref, and its output additionally names the remote's default
    branch (``ref: refs/heads/<name>\\tHEAD``), which the non-default-
    branch check below needs. ``git symbolic-ref refs/remotes/origin/HEAD``
    is NOT a usable local substitute for that — it is unset in this very
    repo (nothing populates it without an explicit ``git remote set-head``)
    — so the remote round-trip is the only reliable source.

    Every ``barn/*`` library's ``pyproject.toml`` is parsed with
    :func:`read_manifest`; a malformed file or an invalid ``os``
    declaration is reported here rather than surfacing later as a crash
    mid-docs-generation or a silently wrong marketstall entry.
    """
    version = git(["--version"], cwd=pipeline.repo_root, timeout=10.0)
    if not version.ok:
        # Nothing else is checkable without git — every remaining probe
        # would report the same missing binary as a different symptom.
        return PreconditionsReport(
            failures=[PreconditionFailure(message="git is not installed.", remedy=GIT_INSTALL_HINT)],
            remote_url=None,
            barn_libraries=[],
        )

    # Whole repo, not scoped to barn/: if the tree is proven clean before the
    # wizard writes anything, any dirt found after a later-step failure is
    # provably this run's own writes, which is what makes a blanket revert
    # safe (see steps/rollback.py). git status --porcelain covers staged,
    # unstaged, and untracked files; .haywire/ ignores itself (ADR 0096).
    dirty = git(
        ["status", "--porcelain", "-uall"],
        cwd=pipeline.repo_root,
        timeout=10.0,
    )
    if dirty.ok and dirty.stdout.strip():
        # A modified lockfile is not work to protect: the bump relocks and commits it anyway.
        dirty_files = [
            line[3:].strip()
            for line in dirty.stdout.splitlines()
            if line.strip() and not _is_modified_lockfile(line)
        ]
    else:
        dirty_files = []
    if dirty_files:
        listed = "\n".join(f"  {f}" for f in dirty_files)
        return PreconditionsReport(
            failures=[
                PreconditionFailure(
                    message=f"Working tree is not clean:\n{listed}",
                    remedy=(
                        "Commit or stash these changes before sharing. The publish pipeline "
                        "reverts everything it writes on failure by resetting the whole working "
                        "tree — anything already uncommitted here would be lost along with it, "
                        "so nothing may be dirty before the wizard starts."
                    ),
                    kind="act",
                    fix_id="commit_dirty_tree",
                    fix_label="Commit changes",
                )
            ],
            remote_url=None,
            barn_libraries=[],
        )

    # ── the project root must BE the git root ───────────────────────────
    # examples_path/tests_path are project-relative and reach the row verbatim,
    # but a consumer resolves them against `origin` at a tag — git-root-relative.
    # Those are the same directory only if the project IS the repository.
    # `haywire init` guarantees it (git init at the project dir), so this guards
    # a relocated or hand-assembled project. Worth guarding because a mismatch
    # is wrong only for CONSUMERS: the publisher's local paths keep working, so
    # nothing surfaces on the machine that could fix it.
    if (pipeline.repo_root / ".haywire").is_dir() is False and _has_haywire_dir_below(pipeline.repo_root):
        return PreconditionsReport(
            failures=[
                PreconditionFailure(
                    message=(
                        "This project is not the root of its git repository. "
                        "Declared example and test paths would resolve against "
                        "the wrong directory for anyone who installs from it."
                    ),
                    remedy=(
                        "Publish from a repository whose root is the project "
                        "itself — `git init` inside the project directory, or "
                        "move the project to the repository root."
                    ),
                )
            ],
            remote_url=None,
            barn_libraries=[],
        )

    barn = pipeline.repo_root / "barn"
    barn_libraries: list[Path] = []
    if not barn.is_dir():
        return PreconditionsReport(
            failures=[
                PreconditionFailure(
                    message=f"No barn/ directory at {pipeline.repo_root}. Is this a haywire project root?",
                    remedy=(
                        "Run this from your haywire project root (the directory containing "
                        "barn/), or run `haywire init <name>` to scaffold a new project."
                    ),
                )
            ],
            remote_url=None,
            barn_libraries=[],
        )

    barn_libraries = pipeline._barn_library_dirs()
    if not barn_libraries:
        return PreconditionsReport(
            failures=[
                PreconditionFailure(
                    message=f"No library with a pyproject.toml under {barn}. Nothing to publish.",
                    remedy=(
                        "Add a library under barn/, each with its own pyproject.toml — "
                        "see docs/haybale/haybale-canon.md for the expected layout."
                    ),
                )
            ],
            remote_url=None,
            barn_libraries=[],
        )

    # ── no library may still carry the reserved `hay-` prefix ──────────────
    # Project-wide, ahead of the per-library loop below: unlike the manifest/
    # path/drift checks that follow, this is not about a library's file
    # contents — a `hay-*` name blocks the library regardless of what else is
    # true about it, so there is no point parsing its manifest first. Scans
    # all of barn_libraries in one pass and reports every offender together
    # (see _reserved_prefix_failure) rather than stopping on whichever
    # library the per-library loop would reach first.
    reserved_offenders: list[tuple[Path, str]] = []
    for lib_dir in barn_libraries:
        module_dir = find_module_dir(lib_dir)
        name = read_raw(module_dir).get("name") if module_dir else None
        if isinstance(name, str) and name.startswith(_RESERVED_LOCAL_PREFIX):
            try:
                rel_lib_dir = lib_dir.relative_to(pipeline.repo_root)
            except ValueError:
                rel_lib_dir = lib_dir
            reserved_offenders.append((rel_lib_dir, name))
    if reserved_offenders:
        return PreconditionsReport(
            failures=[_reserved_prefix_failure(reserved_offenders)],
            remote_url=None,
            barn_libraries=barn_libraries,
        )

    for lib_dir in barn_libraries:
        pyproject_path = lib_dir / "pyproject.toml"
        try:
            rel_path = pyproject_path.relative_to(pipeline.repo_root)
        except ValueError:
            rel_path = pyproject_path
        try:
            rel_lib_dir = lib_dir.relative_to(pipeline.repo_root)
        except ValueError:
            rel_lib_dir = lib_dir
        module_dir = find_module_dir(lib_dir)
        declared = read_raw(module_dir) if module_dir else {}
        rel_declared = f"{rel_lib_dir}/{module_dir.name}/{HAYBALE_TOML}" if module_dir else HAYBALE_TOML
        try:
            read_manifest(lib_dir)
        except InvalidOsDeclarationError as exc:
            # invalid_os_values() re-reads the raw list to compute what
            # the fix would actually do — read_manifest() above already
            # proved the TOML parses (only validation failed), so this
            # read cannot legitimately raise ManifestReadError here.
            invalid_values = invalid_os_values(lib_dir)
            return PreconditionsReport(
                failures=[
                    PreconditionFailure(
                        message=f"Invalid manifest at {rel_declared}: {exc}",
                        remedy=(
                            "`haybale.toml`'s `os` may only declare `macos`, `windows`, `linux`. "
                            "`other` is a runtime sentinel for platforms that don't map to one "
                            "of those three — it is set at runtime and must never be declared. "
                            "Remove it (or the whole invalid entry) from the list."
                        ),
                        kind="act",
                        fix_id="strip_os",
                        fix_label=describe_os_fix(invalid_values),
                        lib_dir=str(rel_lib_dir),
                    )
                ],
                remote_url=None,
                barn_libraries=barn_libraries,
            )
        except ManifestReadError as exc:
            return PreconditionsReport(
                failures=[
                    PreconditionFailure(
                        message=f"Could not read {rel_path}: {exc}",
                        remedy=f"Fix the TOML in {rel_path} so it parses, then try again.",
                    )
                ],
                remote_url=None,
                barn_libraries=barn_libraries,
            )

        # ── declared paths must exist ───────────────────────────────────
        # Checked here and nowhere else. The edit modal accepts any value,
        # because a broken path is nobody's problem until it is published: at
        # that point the row points at nothing for every consumer.
        for field in ("examples_path", "tests_path"):
            declared_path = declared.get(field)
            if not isinstance(declared_path, str) or not declared_path:
                continue
            # Project-relative — the project root is the git root, which the
            # check below enforces.
            if (pipeline.repo_root / declared_path.lstrip("/")).exists():
                continue
            candidates = _path_candidates(pipeline.repo_root, field)
            return PreconditionsReport(
                failures=[
                    PreconditionFailure(
                        message=(
                            f"{rel_declared} declares {field} = {declared_path!r}, which does not exist."
                        ),
                        remedy=(
                            f"Point {field} at a path that exists, or remove the "
                            f"declaration. Paths are relative to the project root."
                        ),
                        kind="act",
                        fix_id=f"set_{field}" if candidates else f"clear_{field}",
                        fix_label=(
                            f"Choose from {len(candidates)} candidate(s)"
                            if candidates
                            else "Remove the declaration"
                        ),
                        lib_dir=str(rel_lib_dir),
                    )
                ],
                remote_url=None,
                barn_libraries=barn_libraries,
            )

        # ── examples must work where the library is installed ──────────
        failure = _examples_failure(pipeline.repo_root, lib_dir, module_dir, declared, rel_lib_dir)
        if failure is not None:
            return PreconditionsReport(failures=[failure], remote_url=None, barn_libraries=barn_libraries)

        # ── pyproject must agree with haybale.toml ──────────────────────
        # No per-field choice: haybale.toml wins. This exists to tell the
        # author their hand-edit is about to be discarded, BEFORE the point
        # of no return — publish would regenerate either way.
        try:
            drift = pyproject_drift(lib_dir)
        except ManifestReadError:
            drift = {}
        if drift:
            fields = ", ".join(sorted(drift))
            return PreconditionsReport(
                failures=[
                    PreconditionFailure(
                        message=(f"{rel_path} disagrees with {rel_declared} on: {fields}."),
                        remedy=(
                            "haybale.toml is canon for these fields; publishing "
                            "regenerates them. Apply the fix to do it now and see "
                            "the result before anything is committed."
                        ),
                        kind="act",
                        fix_id="sync_pyproject",
                        fix_label=f"Regenerate {fields}",
                        lib_dir=str(rel_lib_dir),
                    )
                ],
                remote_url=None,
                barn_libraries=barn_libraries,
            )

    # ── git coordinates need sources a clone can satisfy ────────────────
    # A consumer installs a git row from a clone of this repository, and uv
    # applies the clone's own [tool.uv.sources] there. A path leading out of
    # the repository works on this machine only, so nothing surfaces here.
    escaping = _escaping_path_sources(pipeline.repo_root, barn_libraries)
    if escaping:
        return PreconditionsReport(
            failures=[_escaping_path_sources_failure(escaping)],
            remote_url=None,
            barn_libraries=barn_libraries,
        )

    # No framework-consistency check: the marketstall's `require` is derived
    # from each library's pyproject floor at write time, so the two carriers
    # cannot disagree. The invariant is asserted by a unit test over
    # write_marketstall rather than re-checked on every publish.

    remote = git(["remote", "get-url", "origin"], cwd=pipeline.repo_root, timeout=10.0)
    if not remote.ok or not remote.stdout.strip():
        return PreconditionsReport(
            failures=[
                PreconditionFailure(
                    message="No 'origin' remote is configured.",
                    remedy=_NO_REMOTE_HINT,
                    kind="act",
                    fix_id="add_origin",
                    fix_label="Add origin remote",
                    human_only=True,
                    human_steps=("create_github_repo",),
                )
            ],
            remote_url=None,
            barn_libraries=barn_libraries,
        )

    remote_url = remote.stdout.strip()

    # Host recognition applies only to remotes that NAME a network host.
    # `git remote get-url` legitimately returns a local filesystem path
    # (`/srv/git/foo.git`, a sibling clone, a test's bare repo), for which
    # urlsplit() yields an empty hostname. That is not-a-host, not an
    # unrecognized host: there is no config entry that would make it
    # recognizable and nothing for the marketstall to build a browser URL
    # from, so the probe has no opinion and skips. ssh_to_https() runs first
    # so the scp form (git@host:owner/repo) resolves to its real hostname
    # rather than falling into this same empty-hostname branch.
    https_url = ssh_to_https(remote_url).removesuffix(".git").rstrip("/")
    hostname = (urlsplit(https_url).hostname or "").lower()
    if hostname and resolve_host(hostname) is None:
        return PreconditionsReport(
            failures=[
                PreconditionFailure(
                    message=f"Host '{hostname}' is not recognized.",
                    remedy=(
                        f"Add this to ~/.haywire/config.toml:\n\n"
                        f"[[hosts]]\n"
                        f'hostname = "{hostname}"\n'
                        f'provider = "gitlab"   # or "github"\n\n'
                        f"This only teaches haywire how to build browser-friendly URLs for "
                        f"this host — it has nothing to do with push access."
                    ),
                    kind="act",
                    human_only=True,
                    fix_id="add_host_config",
                    # lib_dir carries the fix's SUBJECT: the hostname here, a
                    # barn library directory for strip_os. Reused rather than
                    # adding a fourth near-identical field, and it keeps the
                    # act-modal from re-parsing `remedy` prose to recover it.
                    fix_label="Add host to config.toml",
                    lib_dir=hostname,
                )
            ],
            remote_url=remote_url,
            barn_libraries=barn_libraries,
        )

    reachable = git_remote(["ls-remote", "--symref", "origin", "HEAD"], cwd=pipeline.repo_root, timeout=60.0)
    if not reachable.ok:
        detail = (reachable.stderr or reachable.stdout).strip().splitlines()
        first = detail[0] if detail else f"exit {reachable.returncode}"
        return PreconditionsReport(
            failures=[_unreachable_failure(remote_url, hostname, first)],
            remote_url=remote_url,
            barn_libraries=barn_libraries,
        )

    default_branch: str | None = None
    remote_head: str | None = None
    # Absent when the remote has never had anything pushed to it (an empty
    # repo has no HEAD to symref) — that is "nothing has ever been shared",
    # not a failure, so default_branch simply stays None and the
    # non-default-branch check below is skipped.
    for line in reachable.stdout.splitlines():
        left, sep, right = line.partition("\t")
        if not sep or right.strip() != "HEAD":
            continue
        if left.startswith("ref: refs/heads/"):
            default_branch = left.removeprefix("ref: refs/heads/").strip()
        else:
            remote_head = left.strip()

    symbolic = git(["symbolic-ref", "-q", "HEAD"], cwd=pipeline.repo_root, timeout=10.0)
    if not symbolic.ok:
        # Genuinely detached: HEAD points straight at a commit rather
        # than a branch ref. `current_branch() == "HEAD"` alone is NOT
        # this test — an unborn branch (a fresh repo before its first
        # commit) prints the same literal "HEAD" from `rev-parse
        # --abbrev-ref HEAD` while `symbolic-ref` still succeeds, so
        # relying on that string would misreport a brand-new project.
        return PreconditionsReport(
            failures=[_detached_head_failure(pipeline)],
            remote_url=remote_url,
            barn_libraries=barn_libraries,
            default_branch=default_branch,
        )

    if default_branch is not None:
        # symbolic.ok already proved HEAD is not detached (above), so
        # current_branch() cannot legitimately return None here — but it
        # is a general-purpose query, not a private helper, so the None
        # case is still handled explicitly rather than assumed away.
        current = pipeline.current_branch()
        if current is None:
            return PreconditionsReport(
                failures=[_detached_head_failure(pipeline)],
                remote_url=remote_url,
                barn_libraries=barn_libraries,
                default_branch=default_branch,
            )
        if current != default_branch:
            # A release PR tags nothing on this branch: its commit goes on a fresh
            # release branch, and CI tags the merge on the default branch. So any
            # branch at origin's default tip will do, a worktree's task branch included.
            wrong = (
                _release_base_failure(
                    pipeline, current=current, default=default_branch, remote_head=remote_head
                )
                if pipeline.pr_mode
                else _wrong_branch_failure(pipeline, current=current, default=default_branch)
            )
            if wrong is not None:
                return PreconditionsReport(
                    failures=[wrong],
                    remote_url=remote_url,
                    barn_libraries=barn_libraries,
                    default_branch=default_branch,
                )

    released = release_state.detect(pipeline.repo_root)
    if released.kind is not release_state.ReleaseKind.NONE:
        return PreconditionsReport(
            failures=[_already_released_failure(released)],
            remote_url=remote_url,
            barn_libraries=barn_libraries,
            default_branch=default_branch,
        )

    if pipeline.first_release:
        first_release_failure, census = _first_release_failure(
            pipeline.repo_root, barn_libraries, remote_url, pr=pipeline.pr_mode
        )
        if census:
            pipeline.pypi_existing, pipeline.pypi_new = census.existing, census.missing
        if first_release_failure:
            return PreconditionsReport(
                failures=[first_release_failure],
                remote_url=remote_url,
                barn_libraries=barn_libraries,
                default_branch=default_branch,
            )
    else:
        census = _pypi_census(pipeline.repo_root, barn_libraries)
        if census and census.missing:
            return PreconditionsReport(
                failures=[_unregistered_pypi_failure(census.missing, census.existing, pr=pipeline.pr_mode)],
                remote_url=remote_url,
                barn_libraries=barn_libraries,
                default_branch=default_branch,
            )

    unsatisfied, unanswered = _floor_check(pipeline.repo_root, barn_libraries)
    if unsatisfied:
        return PreconditionsReport(
            failures=[_unsatisfied_floor_failure(unsatisfied)],
            remote_url=remote_url,
            barn_libraries=barn_libraries,
            default_branch=default_branch,
        )

    pipeline.remote_url = remote_url
    return PreconditionsReport(
        failures=[],
        remote_url=remote_url,
        barn_libraries=barn_libraries,
        default_branch=default_branch,
        warnings=[_unanswered_floor_warning(unanswered)] if unanswered else [],
    )


class _UnsatisfiedFloor(NamedTuple):
    """A requirement no PyPI release satisfies."""

    lib_file: str
    requirement: str
    specifier: str
    name: str
    latest: str


def _non_pypi_sources(pyprojects: list[Path]) -> set[str]:
    """Canonical names that a ``[tool.uv.sources]`` entry takes from git, a URL or a path."""
    names: set[str] = set()
    for pyproject in pyprojects:
        try:
            sources = toml.loads(pyproject.read_text()).get("tool", {}).get("uv", {}).get("sources", {})
        except (OSError, toml.TomlDecodeError):
            continue
        if not isinstance(sources, dict):
            continue
        for package, entries in sources.items():
            for entry in entries if isinstance(entries, list) else [entries]:
                if isinstance(entry, dict) and entry.keys() & {"git", "url", "path", "workspace"}:
                    names.add(canonicalize_name(package))
    return names


def _pypi_release_versions(name: str, *, timeout: float = 5.0) -> list[str] | None:
    """Return the non-yanked release versions of *name* on PyPI, or ``None`` when unanswerable.

    A 404, a network failure or an unreadable answer is ``None``: a package PyPI does
    not list may live on a private index, so only a listed package can be refused.
    """
    import json
    import urllib.request

    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=timeout) as response:
            releases = json.load(response)["releases"]
        return [
            version
            for version, files in releases.items()
            if files and not all(f.get("yanked") for f in files)
        ]
    except Exception:
        return None


def _floor_check(repo_root: Path, barn_libraries: list[Path]) -> tuple[list[_UnsatisfiedFloor], list[str]]:
    """Ask PyPI whether a release satisfies each dependency of each barn library.

    Returns the requirements that no release satisfies and the names PyPI could not
    answer for. Requirements on the project's own libraries, on a git, URL or path
    source, and without a version specifier are not asked.
    """
    pyprojects = [repo_root / "pyproject.toml", *(lib / "pyproject.toml" for lib in barn_libraries)]
    skipped = _non_pypi_sources(pyprojects) | {
        canonicalize_name(n) for n in _library_names(repo_root, barn_libraries)
    }

    unsatisfied: list[_UnsatisfiedFloor] = []
    unanswered: list[str] = []
    answers: dict[str, list[str] | None] = {}
    for lib in barn_libraries:
        try:
            dependencies = (
                toml.loads((lib / "pyproject.toml").read_text()).get("project", {}).get("dependencies", [])
            )
        except (OSError, toml.TomlDecodeError):
            continue
        for text in dependencies:
            try:
                requirement = Requirement(text)
            except InvalidRequirement:
                continue
            name = canonicalize_name(requirement.name)
            if not requirement.specifier or name in skipped:
                continue
            if name not in answers:
                answers[name] = _pypi_release_versions(name)
            versions = answers[name]
            if versions is None:
                if name not in unanswered:
                    unanswered.append(name)
                continue
            parsed = []
            for version in versions:
                try:
                    parsed.append(Version(version))
                except InvalidVersion:
                    continue
            # prereleases=None: a pre-release counts only when the specifier names one.
            if any(requirement.specifier.contains(v, prereleases=None) for v in parsed):
                continue
            stable = [v for v in parsed if not v.is_prerelease]
            latest = max(stable or parsed, default=None)
            unsatisfied.append(
                _UnsatisfiedFloor(
                    lib_file=str((lib / "pyproject.toml").relative_to(repo_root)),
                    requirement=str(requirement),
                    specifier=str(requirement.specifier),
                    name=name,
                    latest=str(latest) if latest else "none",
                )
            )
    return unsatisfied, unanswered


def _unsatisfied_floor_failure(unsatisfied: list[_UnsatisfiedFloor]) -> PreconditionFailure:
    """Refuse a release whose dependency floor no PyPI release meets, naming each wait."""
    listed = "\n".join(f"  {u.lib_file}: {u.requirement}" for u in unsatisfied)
    waits = "\n".join(
        f"  waits for a release of `{u.name}` that satisfies `{u.specifier}`; PyPI's latest is {u.latest}"
        for u in unsatisfied
    )
    return PreconditionFailure(
        message=f"No release on PyPI satisfies these requirements:\n{listed}",
        remedy=(
            "A consumer resolves these from PyPI, so the install fails until the dependency is released.\n"
            f"{waits}\n"
            "Release the dependency first, or lower the floor to a version that exists."
        ),
        code="dependency_floor_unreleased",
    )


def _unanswered_floor_warning(names: list[str]) -> str:
    return "Could not confirm on PyPI that a release satisfies the requirements on: " + ", ".join(names)


def _already_released_failure(state: release_state.ReleaseState) -> PreconditionFailure:
    """Refuse a second release of the same change, saying what to do instead.

    Every message ends in one ``NEXT:``, ``DONE:`` or ``STOP:`` line so a
    caller that cannot judge the situation has exactly one thing to do.
    """
    K = release_state.ReleaseKind
    short = state.sha[:8]
    if state.kind is K.RELEASED:
        return PreconditionFailure(
            message=f"Already released: {state.tag} is tagged at HEAD ({short}) and on origin.",
            remedy="Nothing to do. Do not run `haywire share` again for this change.",
            code="already_released",
        )
    if state.kind is K.UNPUSHED:
        return PreconditionFailure(
            message=f"{state.tag} was committed at HEAD ({short}) but never reached origin.",
            remedy="A release is half done. Bumping again would cut a second version; finish this one.",
            code="unpushed_release",
            next_command="uv run --frozen haywire share --resume",
        )
    if state.kind is K.MERGED_UNTAGGED:
        return PreconditionFailure(
            message=f"{state.tag} is the declared version at HEAD ({short}) but has no tag.",
            remedy=(
                "A release PR was merged and nothing tagged it. Tagging the merge commit "
                "publishes it; bumping again would cut a second version."
            ),
            code="release_merged_untagged",
            next_command="uv run --frozen haywire share --resume",
        )
    if state.kind is K.PR_OPEN:
        return PreconditionFailure(
            message=(
                f"Release PR open, not merged: {state.branch} is on origin and {state.tag} is not released."
            ),
            remedy=(
                "A second release now would collide with it. The owner merges the PR, or closes it "
                f"and deletes {state.branch} on origin. If no PR exists for {state.branch} yet, "
                "open it first (`gh pr create`, or the host's compare page).\nSTOP: wait for the merge."
            ),
            code="release_pr_open",
            human_only=True,
        )
    if state.kind is K.NOTHING_NEW:
        return PreconditionFailure(
            message=f"Nothing to release since {state.tag}: no change under barn/ or pyproject.toml.",
            remedy=(
                "Commit the change you want to publish first, then run share.\nDONE: nothing to release."
            ),
            code="nothing_to_release",
        )
    return PreconditionFailure(
        message=(
            f"An interrupted release left a marker for {state.tag or 'an unknown tag'} "
            f"({state.sha[:8] or '?'}), but HEAD has moved on."
        ),
        remedy=(
            f"Remove the marker only after checking `git tag --list` and `git log` against origin: "
            f"`rm .git/{release_state.MARKER_NAME}`."
        ),
        code="stale_marker",
        human_only=True,
    )


def _escaping_path_sources(repo_root: Path, barn_libraries: list[Path]) -> list[tuple[str, str, str]]:
    """``(file, package, path)`` for every ``path`` source a clone of the repository cannot satisfy.

    Reads ``[tool.uv.sources]`` in the root ``pyproject.toml`` and in every barn
    library's. A path is unsatisfiable when it is absolute or leads outside the
    repository. Returns nothing for a project that declares ``distribute =
    "pypi"``: a PyPI package carries no sources. Unreadable files are skipped.
    """
    from haywire.core.publishing.marketstall import DISTRIBUTE_PYPI, read_distribute

    if read_distribute(repo_root) == DISTRIBUTE_PYPI:
        return []

    repo = Path(os.path.normpath(repo_root))
    found: list[tuple[str, str, str]] = []
    for pyproject in [repo_root / "pyproject.toml", *(lib / "pyproject.toml" for lib in barn_libraries)]:
        try:
            data = toml.loads(pyproject.read_text())
        except (OSError, toml.TomlDecodeError):
            continue
        sources = data.get("tool", {}).get("uv", {}).get("sources", {})
        if not isinstance(sources, dict):
            continue
        try:
            rel_file = str(pyproject.relative_to(repo_root))
        except ValueError:
            rel_file = str(pyproject)
        for package, entries in sources.items():
            # uv allows a list of sources per package, each with its own marker.
            for entry in entries if isinstance(entries, list) else [entries]:
                path = entry.get("path") if isinstance(entry, dict) else None
                if not isinstance(path, str):
                    continue
                # normpath, not resolve(): a barn/ symlink must not carry the check out of the repo.
                target = Path(os.path.normpath(pyproject.parent / path))
                if Path(path).is_absolute() or not target.is_relative_to(repo):
                    found.append((rel_file, package, path))
    return found


def _escaping_path_sources_failure(escaping: list[tuple[str, str, str]]) -> PreconditionFailure:
    """No ``fix_id``: the author decides between removing the links and publishing to PyPI."""
    listed = "\n".join(f"  {rel_file}: {package} = {path}" for rel_file, package, path in escaping)
    return PreconditionFailure(
        message=f"These [tool.uv.sources] paths point outside the repository:\n{listed}",
        remedy=(
            'This project publishes git coordinates (`distribute = "git"`), so a consumer '
            "installs from a clone of this repository, and uv applies these sources there. "
            "A path outside the repository does not exist in the clone, so the consumer's "
            "`uv lock` and `uv run` fail. They work on this machine only because the path "
            "exists here.\n\n"
            'Either remove these entries before sharing, or set `distribute = "pypi"` in '
            "`[tool.haywire.marketstall]` of the root pyproject.toml and upload the package "
            "to PyPI yourself: a PyPI package carries no sources."
        ),
    )


def _branches_containing_head(pipeline: SharePipeline) -> list[str]:
    """Branch names that already contain the current commit.

    ``git branch --contains HEAD`` prefixes each line ``"* "`` (current) or
    ``"  "`` (other); a detached HEAD also emits a synthetic
    ``(HEAD detached at <sha>)`` line, which is not a branch name and is
    filtered out.
    """
    result = git(["branch", "--contains", "HEAD"], cwd=pipeline.repo_root, timeout=10.0)
    names = []
    for line in result.stdout.splitlines():
        name = line[2:].strip() if len(line) >= 2 else line.strip()
        if not name or name.startswith("(HEAD detached"):
            continue
        names.append(name)
    return names


def _detached_head_failure(pipeline: SharePipeline) -> PreconditionFailure:
    """The detached-HEAD failure, offering an in-place switch when it is safe.

    Two situations wear the same name and need opposite advice:

    * **Nothing to lose** — HEAD is already contained in a branch (you checked
      out a tag or a commit and did not commit on top). Switching just moves
      HEAD, so the fix is offered as a button.
    * **Work would be orphaned** — commits were made while detached and no
      branch contains them. ``git switch`` would leave them unreachable, so no
      button is offered and the remedy says to save the work first.

    Stating WHY publishing is blocked matters as much as stating the command:
    "HEAD is detached" plus a bare ``git switch`` told the user what to type
    without telling them what was wrong or what they risked.
    """
    names = _branches_containing_head(pipeline)
    blocked = (
        "Publishing tags the commit it creates and pushes it to a branch, "
        "and a detached HEAD is on no branch — so there is nothing to push to."
    )

    if names:
        target = names[0]
        others = f" (also on {', '.join(f'`{n}`' for n in names[1:])})" if len(names) > 1 else ""
        return PreconditionFailure(
            message="HEAD is detached — no branch is currently checked out.",
            remedy=(
                f"{blocked}\n\n"
                f"This commit is already on `{target}`{others}, so switching to it loses "
                f"nothing — it only moves HEAD back onto the branch."
            ),
            kind="act",
            fix_id="switch_branch",
            fix_label=f"Switch to {target}",
            lib_dir=target,
            next_command=f"git switch {target}",
        )

    return PreconditionFailure(
        message="HEAD is detached, and this commit is not on any branch.",
        remedy=(
            f"{blocked}\n\n"
            "Switching away now would leave this commit unreachable. Put it on a "
            "branch first:\n\n"
            "  git switch -c my-branch\n\n"
            "then publish from there."
        ),
    )


def _release_base_failure(
    pipeline: SharePipeline, *, current: str, default: str, remote_head: str | None
) -> PreconditionFailure | None:
    """``None`` when *current* sits exactly at origin's *default* tip, where a release PR starts.

    Ahead would put unreviewed commits into the release, behind would release an
    old state: both refused.
    """
    head = git(["rev-parse", "HEAD"], cwd=pipeline.repo_root, timeout=10.0)
    if remote_head is not None and head.ok and head.stdout.strip() == remote_head:
        return None
    return PreconditionFailure(
        message=f"`{current}` is not at the latest `{default}` on origin.",
        remedy=(
            f"A release PR is built from origin's `{default}` as it is now. Run `share --pr` on "
            f"`{default}` itself, or on a branch with nothing of its own, brought up to date:\n\n"
            f"  git fetch origin && git merge --ff-only origin/{default}"
        ),
        next_command=f"git fetch origin && git merge --ff-only origin/{default}",
    )


def _wrong_branch_failure(pipeline: SharePipeline, *, current: str, default: str) -> PreconditionFailure:
    """Return the failure for a branch that is not the remote's default.

    A release is made only from the default branch
    (``docs/architecture/sharing/share-pipeline-arch.md``, *Invariants*). When
    the default branch already contains every commit of the current one, the
    failure offers a *Switch* fix; otherwise it offers no fix and tells the
    user to merge the branch first.
    """
    contained = git(["merge-base", "--is-ancestor", "HEAD", default], cwd=pipeline.repo_root, timeout=10.0)
    blocked = (
        "Publishing always happens on the default branch, so the tag and the "
        "marketstall URLs point at a ref that will still exist later — a feature "
        "branch usually disappears when it merges."
    )

    if contained.ok:
        return PreconditionFailure(
            message=f"Currently on `{current}`, but the repository publishes from `{default}`.",
            remedy=(
                f"{blocked}\n\n"
                f"`{current}` has nothing that `{default}` does not already contain, so "
                f"switching loses no work."
            ),
            kind="act",
            fix_id="switch_branch",
            fix_label=f"Switch to {default}",
            lib_dir=default,
            next_command=f"git switch {default}",
        )

    return PreconditionFailure(
        message=f"Currently on `{current}`, but the repository publishes from `{default}`.",
        remedy=(
            f"{blocked}\n\n"
            f"`{current}` has commits that `{default}` does not. Merge them first, or "
            f"publish after this branch lands:\n\n"
            f"  git switch {default}\n\n"
            f"Nothing is lost either way — `{current}` keeps its commits."
        ),
    )


def _pypi_name_is_registered(name: str, *, timeout: float = 5.0) -> bool | None:
    """Whether *name* exists on PyPI. ``None`` when the question is unanswerable.

    Three-valued on purpose. A network failure, a proxy, or an offline machine
    must not fail a publish — it is not evidence the name is missing, and the
    author may be about to push a tag whose CI does the upload from a network
    that can reach PyPI perfectly well. Only a definite 404 is a "no".
    """
    import urllib.error
    import urllib.request

    try:
        with urllib.request.urlopen(f"https://pypi.org/pypi/{name}/json", timeout=timeout) as response:
            return bool(response.status == 200)
    except urllib.error.HTTPError as exc:
        return False if exc.code == 404 else None
    except Exception:
        return None


class _PypiCensus(NamedTuple):
    """Which of a project's distribution names PyPI knows."""

    existing: list[str]
    missing: list[str]
    unknown: list[str]


def _pypi_census(repo_root: Path, barn_libraries: list[Path]) -> _PypiCensus | None:
    """Ask PyPI about every library name, or ``None`` when the project does not declare ``pypi``.

    A git project never pays for a network round trip. The failure the answer
    prevents is a marketstall advertising ``install_spec = "haybale-foo==1.2.3"``
    for a name nobody can resolve, which is invisible until a consumer installs.
    """
    from haywire.core.publishing.marketstall import DISTRIBUTE_PYPI, read_distribute

    if read_distribute(repo_root) != DISTRIBUTE_PYPI:
        return None

    census = _PypiCensus([], [], [])
    for name in _library_names(repo_root, barn_libraries):
        registered = _pypi_name_is_registered(name)
        if registered is True:
            census.existing.append(name)
        elif registered is False:
            census.missing.append(name)
        else:
            census.unknown.append(name)
    return census


def _unregistered_pypi_names(repo_root: Path, barn_libraries: list[Path]) -> list[str]:
    """Declared-`pypi` libraries whose distribution name is not on PyPI."""
    census = _pypi_census(repo_root, barn_libraries)
    return census.missing if census else []


_FIRST_RELEASE_COMMAND = "uv run --frozen haywire share --first-release"


def _library_names(repo_root: Path, barn_libraries: list[Path]) -> list[str]:
    """Distribution names: ``haybale.toml``'s ``name``, else the library's ``[project].name``."""
    import toml

    names: list[str] = []
    for lib_dir in barn_libraries:
        module_dir = find_module_dir(lib_dir)
        name = read_raw(module_dir).get("name") if module_dir else None
        if not isinstance(name, str) or not name:
            try:
                name = toml.loads((lib_dir / "pyproject.toml").read_text()).get("project", {}).get("name")
            except (OSError, toml.TomlDecodeError):
                name = None
        if isinstance(name, str) and name:
            names.append(name)
    return names


def _first_release_failure(
    repo_root: Path, barn_libraries: list[Path], remote_url: str, *, pr: bool = False
) -> tuple[PreconditionFailure | None, _PypiCensus | None]:
    """Why ``--first-release`` cannot proceed, or ``None``, with the PyPI census when one was taken.

    The flag asserts that the owner registered a pending publisher for each new
    name, which PyPI offers no way to check. What can be checked is that at least
    one name answers 404 (there is something to create) and that PyPI could be
    reached for every name. A name that exists is assumed to be the owner's, as in
    an ordinary release. With *pr* a next command keeps ``--pr``.
    """
    from haywire.core.publishing.human_steps import github_owner_repo
    from haywire.core.publishing.marketstall import DISTRIBUTE_PYPI, read_distribute

    if read_distribute(repo_root) != DISTRIBUTE_PYPI:
        return (
            PreconditionFailure(
                message='--first-release only applies to a project that declares `distribute = "pypi"`.',
                remedy='Set `distribute = "pypi"` under `[tool.haywire.marketstall]` in the root pyproject.',
                code="first_release_not_pypi",
            ),
            None,
        )
    if github_owner_repo(remote_url) is None:
        return (
            PreconditionFailure(
                message=f"The first PyPI release is automated for github.com only (origin: {remote_url}).",
                remedy="Register the trusted publisher for your host by hand: https://docs.pypi.org/trusted-publishers/",
                code="first_release_host",
                human_only=True,
            ),
            None,
        )
    census = _pypi_census(repo_root, barn_libraries)
    assert census is not None  # distribute = "pypi" was checked above
    if census.unknown:
        return (
            PreconditionFailure(
                message="Could not reach PyPI to confirm these names: " + ", ".join(sorted(census.unknown)),
                remedy="Check the network connection and run the same command again.",
                code="first_release_unverified",
                next_command=_FIRST_RELEASE_COMMAND + (" --pr" if pr else ""),
            ),
            census,
        )
    if not census.missing:
        return (
            PreconditionFailure(
                message="Every name already exists on PyPI: " + ", ".join(sorted(census.existing)),
                remedy=(
                    "There is no project to create: drop --first-release.\n"
                    "If a name belongs to someone else, rename the library before releasing."
                ),
                code="first_release_name_exists",
            ),
            census,
        )
    return None, census


def _unregistered_pypi_failure(
    names: list[str], existing: list[str] | None = None, *, pr: bool = False
) -> PreconditionFailure:
    """No ``fix_id``: registering a PyPI project needs a human on pypi.org.

    *existing* are the names already on PyPI. When there are some, the release that
    follows adds a version to them and creates the rest, so it needs ``--bump``. With *pr*
    the next command keeps ``--pr``, so the first release goes through a release PR too.
    """
    listed = "\n".join(f"  - {name}" for name in sorted(names))
    command = _FIRST_RELEASE_COMMAND + (" --bump patch" if existing else "") + (" --pr" if pr else "")
    return PreconditionFailure(
        message=(
            'This project declares `distribute = "pypi"`, but '
            f"{'these names are' if len(names) > 1 else 'this name is'} not registered on PyPI:\n"
            f"{listed}"
        ),
        remedy=(
            'Every row this publish writes would carry `install_spec = "<name>==<version>"`, '
            "which nobody can install until the distribution exists.\n\n"
            "The first upload creates the project. The owner registers a pending publisher for "
            "each missing name (below), then the first release runs with --first-release: it tags "
            "the current version and CI uploads it."
            + (
                "\nThe other names are already on PyPI, so the release needs a new version: add "
                "--bump (patch|minor|major|X.Y.Z)."
                if existing
                else ""
            )
            + "\n\n"
            'Or set `distribute = "git"` in `[tool.haywire.marketstall]` to publish git '
            "coordinates instead.\n\n"
            "This check is skipped when PyPI cannot be reached, so it never blocks an "
            "offline publish."
        ),
        code="first_release_required",
        human_only=True,
        human_steps=("pypi_pending_publisher", "github_pypi_environment"),
        human_names=tuple(sorted(names)),
        next_command=command,
    )


#: Where the sharing guide explains git remote requirements — the fallback for
#: a host with no auth docs of its own (a self-hosted Gitea, a filesystem
#: remote). The published site (the newest release's version, ``latest/``),
#: not a repo path, so it is useful from an installed copy that has no docs/
#: directory.
#:
#: The origin is ``site_url`` in mkdocs.yml. Restated here rather than read
#: from it because this runs in an INSTALLED venv, where that file does not
#: exist — ``tests/share_pipeline/test_unreachable_remedy.py`` fails if the
#: two ever diverge, the same guard LOCKSTEP_DISTS uses for the release config.
SHARING_GUIDE_URL = (
    "https://going-haywire.github.io/haywire/docs/latest/guides/sharing-libraries/#41-git-requirements"
)


def _unreachable_failure(remote_url: str, hostname: str, detail: str) -> PreconditionFailure:
    """The unreachable-origin failure, pointed at the RIGHT docs page.

    Two things are knowable here, and each narrows the advice:

    * **The transport.** ``git@host:owner/repo`` authenticates with an SSH
      key; ``https://host/owner/repo`` with a token or a credential helper.
      They fail differently and their docs pages are different, so naming the
      wrong one sends the reader somewhere that cannot help.
    * **The host.** ``resolve_host()`` already ran above and honours
      ``[[hosts]]`` config, so a self-hosted GitLab resolves to the GitLab
      provider and gets GitLab's docs rather than a generic shrug.

    Falls back to the sharing guide when the host is unrecognized or ships no
    auth docs. Never guesses a URL from the hostname: a wrong link is worse
    than no link, because it looks authoritative.

    The URL travels on ``doc_url``, not inside ``remedy`` — see
    :class:`PreconditionFailure`, where a URL buried in prose renders as dead
    text the user has to select and copy.
    """
    ssh = remote_url.startswith("git@") or remote_url.startswith("ssh://")
    transport = "ssh" if ssh else "https"
    how = (
        "This is an SSH remote, so it authenticates with an SSH key — check that "
        "the key is registered with the host and that ssh-agent is running."
        if ssh
        else "This is an HTTPS remote, so it authenticates with a token or a git "
        "credential helper — check that a credential is cached for this host."
    )

    provider = resolve_host(hostname) if hostname else None
    docs = getattr(provider, "auth_docs", {}).get(transport) if provider is not None else None

    if docs and provider is not None:
        # `label`, not name.title(): "github".title() is "Github", which is not
        # how the brand is written.
        brand = getattr(provider, "label", provider.name)
        doc_url, doc_label = docs, f"{brand}'s authentication guide"
    else:
        doc_url, doc_label = SHARING_GUIDE_URL, "Setting up a git remote"

    return PreconditionFailure(
        message=f"Cannot reach origin ({remote_url}): {detail}",
        remedy=(
            "The check exercises the same credential path a publish uses, so "
            f"this is what publishing would hit.\n\n{how}"
        ),
        doc_url=doc_url,
        doc_label=doc_label,
        human_only=True,
    )
