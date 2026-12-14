"""Generate a marketplace.toml snippet for sharing a haybale library.

Reads metadata from the library's pyproject.toml and detects the git
remote URL to produce a ready-to-paste TOML block.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

import toml

from haywire.core.library.dep_detect import find_module_dir
from haywire.core.library.haybale import Deprecation, Haybale
from haywire.core.library.haybale_toml import (
    read_haybale,
    read_haybale_toml_lenient,
    read_raw,
)
from haywire.core.marketstall.host_providers import resolve_host, ssh_to_https
from haywire.core.marketstall.requirement import haywire_core_requirement
from haywire.core.publishing.barn import barn_library_dirs
from haywire.core.publishing.manifest.reader import read_manifest
from haywire.core.publishing.readme import _update_repo_readmes
from haywire.core.publishing.url import (
    _derive_url,
    _find_git_root,
    _get_remote_url,
)

#: How a project's libraries reach consumers. Project-scoped, not per-library:
#: the unit of publishing is the project — one tag, one marketstall, one mode.
DISTRIBUTE_GIT = "git"
DISTRIBUTE_PYPI = "pypi"


def read_distribute(repo_root: Path) -> str:
    """Read ``[tool.haywire.marketstall].distribute`` — ``"git"`` (default) or ``"pypi"``.

    Declares the coordinate this project's rows install by. Declared rather
    than probed: a probe of PyPI answers wrongly for exactly the release that
    matters most, the first one, where the name is not registered yet.

    Lenient like the rest of the read-to-report helpers here — a missing file,
    malformed TOML, an absent key or an unrecognised value all mean ``"git"``,
    which is the behaviour every project had before this existed. An author who
    typos the value gets git rows rather than a failed publish; preconditions
    are where a declaration is checked, not here.
    """
    try:
        data = toml.loads((repo_root / "pyproject.toml").read_text())
    except (OSError, toml.TomlDecodeError):
        return DISTRIBUTE_GIT
    block = data.get("tool", {}).get("haywire", {}).get("marketstall", {})
    if not isinstance(block, dict):
        return DISTRIBUTE_GIT
    value = block.get("distribute")
    return DISTRIBUTE_PYPI if value == DISTRIBUTE_PYPI else DISTRIBUTE_GIT


def _declared_deprecation(declared_raw: dict) -> Deprecation | None:
    """The library's `[deprecated]` block as a :class:`Deprecation`, or None.

    Strict where the consumer-side parser is lenient: a block the publisher
    cannot serialize is an authoring mistake, and failing here shows it to the
    one person who can fix it. Dropping it silently would publish a library
    whose retirement notice exists locally and nowhere else.
    """
    block = declared_raw.get("deprecated")
    if block is None:
        return None
    if not isinstance(block, dict):
        raise ValueError(f"[deprecated] must be a table, got {type(block).__name__}")
    since = block.get("since")
    if not isinstance(since, str) or not since:
        raise ValueError(
            "[deprecated] requires `since` — the version the notice landed in. "
            "Without it a user cannot be told whether their version predates it."
        )
    # str(...) on every field is belt-and-braces. `read_raw` normalises through
    # `tomlio.to_builtin()` at the parse boundary, so tomlkit's str subclass — which
    # `toml.dumps` serializes as a *sequence of characters* — no longer reaches
    # here. Kept because this row is also built from hand-passed dicts in tests.
    return Deprecation(
        since=str(since),
        reason=str(block.get("reason", "")),
        successor=str(block.get("successor", "")),
    )


def _build_entry_for_library(
    lib_dir: Path, *, tag: str | None = None, distribute: str = DISTRIBUTE_GIT
) -> dict | None:
    """Build a marketplace entry for one library directory.

    Returns the entry dict (TOML-serializable), or None if `lib_dir` lacks a
    pyproject.toml. Used by both `haywire share` (single library, stdout) and
    `haywire share` (every barn library, aggregated to file).

    ``distribute`` decides the coordinate a consumer installs by, and is the
    project's declaration — see :func:`read_distribute`:

    * ``"git"`` — ``{name} @ git+{origin}.git@{tag}#subdirectory={rel}``, and
      ``source = "git"``.
    * ``"pypi"`` — ``{name}=={version}``, and ``source = "pypi"``. The row then
      installs the version it advertises, so the update comparison
      (``installed < version``) resolves instead of showing forever.

    Exactly one coordinate per version, never both: ``identity_matches`` reads
    a PyPI row and a git row of the same name as *different libraries*, so a
    consumer subscribed to two feeds that disagree is asked to block one of two
    rows describing one release.

    When `tag` is given (the full SharePipeline always supplies it — the
    version is resolved and tag-collision-checked in step 3, well before this
    runs in step 5), a git ``install_spec`` pins to that tag, naming the exact
    commit a consumer will get. It is the entry's ONLY ref: ``examples_path``,
    ``tests_path`` and the derived module directory all resolve against it, so
    no two fields can disagree about which commit was published. When `tag` is
    None (standalone `write_marketstall()` calls, or a repo with no tags yet),
    a git install_spec floats to the branch as before. A pypi install_spec is
    pinned either way — its ref is the version, which is always known. It names no
    commit, though, so a pypi row carries the tag as ``ref`` and the package's folder in
    the repository as ``path``; both stay empty without a tag.

    The framework requirement is DERIVED from this library's own
    ``haywire-core`` floor, not passed in: the pyproject is the truth and
    ``require`` is its projection, so a standalone call and a full pipeline run
    emit the same value and neither can publish a stale one. Per-library, so a
    library whose floor genuinely differs is reported honestly instead of being
    flattened to one project-wide string.
    """
    pyproject_path = lib_dir / "pyproject.toml"
    if not pyproject_path.exists():
        return None

    data = read_manifest(lib_dir)
    project = data.get("project", {})

    module_dir = find_module_dir(lib_dir)

    # haybale.toml is canon for everything descriptive AND for name/version.
    # Only `require` below is derived from pyproject — it is a projection of
    # [project] dependencies, which pyproject does own.
    declared = read_haybale(module_dir) if module_dir else Haybale(name="")

    name = declared.name or lib_dir.name
    version = declared.version or project.get("version", "0.0.0")
    description = declared.description
    tags = list(declared.tags)
    authors = list(declared.authors)

    # Derived, never passed in: the library's own floor IS the requirement, and
    # the entry is its projection. None (undeclared) omits the key entirely;
    # the bare name (declared, no floor) is emitted, because those two states
    # are different answers and the field is shaped to tell them apart.
    require = haywire_core_requirement([str(entry) for entry in project.get("dependencies", []) or []])

    git_root = _find_git_root(lib_dir)
    remote_url = _get_remote_url(git_root) if git_root else None

    subdirectory: Path | str
    if remote_url:
        assert git_root is not None
        https_url = ssh_to_https(remote_url)
        https_url = https_url.removesuffix(".git")
        subdirectory = lib_dir.relative_to(git_root)
        if tag:
            install_spec = f"{name} @ git+{https_url}.git@{tag}#subdirectory={subdirectory}"
        else:
            install_spec = f"{name} @ git+{https_url}.git#subdirectory={subdirectory}"
    else:
        https_url = ""
        subdirectory = (
            lib_dir.relative_to(Path.cwd()) if lib_dir.is_relative_to(Path.cwd()) else lib_dir.name
        )
        install_spec = f"{name} @ git+https://<REPO_URL>.git#subdirectory={subdirectory}"

    # The git coordinate above is still computed under `distribute = "pypi"`:
    # `origin` and the repo-relative paths are derived from the same remote, and
    # a PyPI row carries them so a consumer can still reach the source.
    #
    # `name==version` names no commit and no folder, so a PyPI row carries both as `ref` and
    # `path` instead, and only then: a git install_spec already names them, and two fields
    # that say the same thing could disagree. Without a tag there is no commit to name.
    ref = ""
    row_path = ""
    if distribute == DISTRIBUTE_PYPI:
        install_spec = f"{name}=={version}"
        if tag and remote_url:
            ref = tag
            row_path = "" if str(subdirectory) == "." else Path(subdirectory).as_posix()

    label_fallback = name.removeprefix("haybale-").replace("-", " ").replace("_", " ").title()
    label = declared.label or label_fallback
    # Module names, as declared — the row carries them verbatim so a consumer
    # can match them against installed libraries' module_name.
    linked = list(read_haybale_toml_lenient(module_dir).get("linked_libraries") or []) if module_dir else []

    # No ref is read here any more. It used to be needed because this function
    # baked raw-content URLs, and getting the branch wrong ("main" against a
    # repo whose default is "master") emitted URLs that 404'd forever. Rows now
    # carry repo-relative paths, and the ref lives in install_spec alone — so
    # the two can no longer disagree, and there is nothing left to guess.

    os_decl: list[str] = list(read_haybale_toml_lenient(module_dir).get("os") or []) if module_dir else []

    # examples_path/tests_path are PROJECT-relative and reach the row verbatim.
    # `notes` is a bare filename inside the package directory. Neither is
    # prefixed here: the consumer resolves them against `origin` at
    # install_spec's ref — see haywire.core.marketstall.locate.
    declared_raw = read_raw(module_dir) if module_dir else {}

    # Phase A wrote origin + origin_provider into haybale.toml before anything
    # here ran, so the declaration is preferred: the row and the shipped file
    # then carry one answer rather than two derived independently.
    #
    # The fallback covers a standalone `write_marketstall()` — CI's generator,
    # or `haywire share` on a checkout that never ran the wizard — where nothing
    # has written the declaration yet.
    origin = declared_raw.get("origin") or (https_url if remote_url else "")
    origin_provider = declared_raw.get("origin_provider", "")
    if not origin_provider and origin:
        hostname = urlparse(origin).hostname
        provider = resolve_host(hostname) if hostname else None
        origin_provider = provider.name if provider else ""

    return Haybale(
        name=name,
        label=label,
        version=version,
        require=require or "",
        description=description,
        authors=authors,
        source=distribute,
        install_spec=install_spec,
        ref=ref,
        path=row_path,
        tags=tags,
        os=os_decl,
        linked_libraries=linked,
        origin=origin,
        origin_provider=origin_provider,
        notes=declared_raw.get("notes", ""),
        homepage_url=declared.homepage_url,
        documentation_url=declared.documentation_url,
        issues_url=declared.issues_url,
        examples_path=declared_raw.get("examples_path", ""),
        tests_path=declared_raw.get("tests_path", ""),
        # Carried into the row so a consumer sees the notice before installing.
        # The [project] classifiers projection cannot serve that: it drops both
        # `reason` and `successor`, and nothing in the studio reads PyPI
        # metadata.
        deprecated=_declared_deprecation(declared_raw),
    ).to_dict()


class NoBarnError(RuntimeError):
    """Raised when `haywire share` is invoked on a repo with no `barn/` directory."""


@dataclass(frozen=True)
class MarketstallWriteResult:
    """Output of :func:`write_marketstall`.

    ``readmes`` lists only the READMEs actually rewritten (they had the marker
    pair AND the URL changed), so a caller staging ``written`` never stages a
    file it didn't touch. ``tagged_url`` mirrors ``share_url`` pinned to the
    ``tag`` passed in (None when no tag was given or derivation failed).
    """

    out_path: Path
    share_url: str | None
    warning: str | None
    readmes: list[Path]
    tagged_url: str | None = None

    @property
    def written(self) -> list[Path]:
        return [self.out_path, *self.readmes]


def build_marketstall_entries(repo_root: Path, *, tag: str | None = None) -> list[dict]:
    """Build a marketstall entry for every ``barn/*`` library, sorted by directory.

    The feed's contract is "every haybale this repo offers", so it is always
    rebuilt from disk in full — a partial rebuild silently deletes the entries
    of libraries that weren't part of this run.

    ``tag``, when given, pins every entry's ``install_spec`` — the entry's only
    ref — to that tag instead of the current branch. See
    :func:`_build_entry_for_library`.

    ``[tool.haywire.marketstall].distribute`` is read once here, from the repo
    root, and applied to every entry: the unit of publishing is the project, so
    a repo cannot emit some git rows and some PyPI ones.

    Each entry's framework requirement is derived from that library's own
    ``haywire-core`` floor — see :func:`_build_entry_for_library`.

    Raises :class:`NoBarnError` when ``<repo_root>/barn`` does not exist.
    """
    barn = repo_root / "barn"
    if not barn.is_dir():
        raise NoBarnError(f"no barn/ directory at {repo_root}")

    distribute = read_distribute(repo_root)
    entries: list[dict] = []
    for lib_dir in barn_library_dirs(repo_root):
        entry = _build_entry_for_library(lib_dir, tag=tag, distribute=distribute)
        if entry is not None:
            entries.append(entry)
    return entries


_MARKETSTALL_HEADER = (
    "# marketstall.toml — share this file's raw URL so others can subscribe to your library feed\n"
    "# Run: haywire share   to update this file\n\n"
)


def write_marketstall(
    repo_root: Path,
    *,
    update_readme: bool = True,
    tag: str | None = None,
) -> MarketstallWriteResult:
    """Rebuild ``<repo_root>/marketstall.toml`` from every ``barn/*`` library.

    Deliberately does NOT run the dependency detect step: that is the pipeline's
    own step, where the author resolves what they choose to resolve, and a
    second gate here would re-ask a settled question. Prints nothing — callers
    own their own output.

    ``tag``, when given, pins every entry's ``install_spec`` to that tag
    rather than the current branch. The share pipeline always supplies it
    (the version is resolved and reserved in step 3, before this runs in
    step 5); direct/standalone callers that don't have a tag yet get the
    previous branch-based behavior unchanged.

    Every entry's ``require`` is derived from that library's pyproject floor at
    write time, so a standalone call emits the same value the pipeline would.
    """
    entries = build_marketstall_entries(repo_root, tag=tag)

    out_path = repo_root / "marketstall.toml"
    out_path.write_text(_MARKETSTALL_HEADER + toml.dumps({"haybales": entries}))

    url_result = _derive_url(repo_root, out_path, tag=tag)
    readmes: list[Path] = []
    if url_result.share_url is not None and update_readme:
        readmes = _update_repo_readmes(
            repo_root,
            url_result.share_url,
            tagged_url=url_result.tagged_url,
        )

    return MarketstallWriteResult(
        out_path=out_path,
        share_url=url_result.share_url,
        warning=url_result.warning,
        readmes=readmes,
        tagged_url=url_result.tagged_url,
    )
