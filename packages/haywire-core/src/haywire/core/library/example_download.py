"""Downloading a library's examples into the Examples volume, and the stamp that tells their version.

A library's index (``docs/index.json``) lists every file of its example folder and says where
the library was published from. :func:`example_download` turns that into one raw URL per file,
at the release's tag, so any host with a provider works and no tree API is needed. The files
land in ``<Examples>/<haybale-name>/``, where the examples' own volume paths
(``haywire-core:volume:examples`` + ``<haybale-name>/assets/…``) find them unchanged. Files
under ``outputs/``, what a graph wrote, are never downloaded.

The download writes a stamp (:data:`STAMP_FILE`) and a ``.gitignore`` into the folder. The
stamp names the version, so an older release never overwrites a newer one; a folder without a
stamp is an author's own and is never written over.
"""

from __future__ import annotations

import json
import logging
import shutil
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

from packaging.version import InvalidVersion, Version

from haywire.core.errors import Refusal
from haywire.core.library.examples import OUTPUTS_FOLDER, ExampleFile
from haywire.core.library.index import IndexFile, IndexSource, read_index
from haywire.core.marketstall.host_providers import resolve_host
from haywire.core.volumes import EXAMPLES_KEY, VolumeError, volume_location

logger = logging.getLogger(__name__)

__all__ = [
    "STAMP_FILE",
    "ExampleDownload",
    "ExamplesState",
    "example_download",
    "newer_download",
    "read_stamp",
]

STAMP_FILE = ".haywire-examples.json"
"""The stamp a download writes into a library's folder of the Examples volume."""

STAMP_SCHEMA = 1

_GITIGNORE = "*\n"
_TIMEOUT_S = 30.0

#: Fetches one URL and returns its body; raises ``OSError`` (``urllib.error.URLError`` included).
Fetch = Callable[[str], bytes]


class ExamplesState(StrEnum):
    """What a library's folder of the Examples volume holds, against the installed version."""

    ABSENT = "absent"
    """Nothing there yet."""
    OWN = "own"
    """Files but no stamp: an author's own examples, never written over."""
    OLDER = "older"
    """A download of an older release; an update replaces it."""
    CURRENT = "current"
    """A download of the installed release."""
    NEWER = "newer"
    """A download of a newer release, which an older one never replaces."""


@dataclass(frozen=True)
class ExampleStamp:
    """The stamp of a downloaded folder: the index's keys, in the index's shape."""

    library: str
    version: str
    source: IndexSource
    files: tuple[ExampleFile, ...]


@dataclass(frozen=True)
class ExampleDownload:
    """One library's examples, ready to download into its folder of the Examples volume.

    Attributes:
        library: The library's id.
        version: The installed version, which the files belong to.
        folder: The target, ``<Examples>/<haybale-name>/``.
        files: Every file of the library's example folder, from its index.
        urls: The raw URL of each file, in the order of *files*.

    Example::

        download = example_download(identity.folder_path)
        if download is not None and download.state is ExamplesState.ABSENT:
            download.run()
    """

    library: str
    version: str
    source: IndexSource
    folder: Path
    files: tuple[ExampleFile, ...]
    urls: tuple[str, ...]

    @property
    def total_size(self) -> int:
        """The size of all files together, in bytes."""
        return sum(file.size for file in self.files)

    @property
    def stamp(self) -> ExampleStamp | None:
        """The stamp in the target folder, or ``None`` when there is none (or it cannot be read)."""
        return read_stamp(self.folder)

    @property
    def state(self) -> ExamplesState:
        """What the target folder holds, against :attr:`version`."""
        stamp = self.stamp
        if stamp is None:
            has_files = self.folder.is_dir() and any(self.folder.iterdir())
            return ExamplesState.OWN if has_files else ExamplesState.ABSENT
        order = _compare(stamp.version, self.version)
        if order < 0:
            return ExamplesState.OLDER
        return ExamplesState.CURRENT if order == 0 else ExamplesState.NEWER

    def run(self, fetch: Fetch | None = None, on_progress: Callable[[int, int], None] | None = None) -> None:
        """Download every file into :attr:`folder`, all or nothing; nothing to do when it is current.

        The files go into a hidden staging folder first; the folder is replaced only once every
        file arrived with the size the index gives. Files an older download put there that this
        release no longer has are removed; files someone added are kept.

        Args:
            fetch: Returns a URL's body; the default fetches it over the network.
            on_progress: Called with ``(files done, files in all)`` after each file.

        Raises:
            Refusal: If the folder holds an author's own examples or a newer release, or a file
                could not be fetched or came with another size (a Git LFS file arrives as its
                pointer). The folder is then as it was.
        """
        state = self.state
        if state is ExamplesState.OWN:
            raise Refusal(f"{self.folder} holds examples of your own; a download never writes over them.")
        if state is ExamplesState.NEWER:
            stamp = self.stamp
            newer = stamp.version if stamp is not None else "?"
            raise Refusal(
                f"The examples of {self.library} {newer} are already in {self.folder}; "
                f"{self.version} is older and does not replace them."
            )
        if state is ExamplesState.CURRENT:
            return
        fetch = fetch or _fetch
        staging = self.folder.parent / f".{self.folder.name}.part"
        shutil.rmtree(staging, ignore_errors=True)
        try:
            for done, (file, url) in enumerate(zip(self.files, self.urls, strict=True), start=1):
                body = self._fetch_one(fetch, file, url)
                target = staging / PurePosixPath(file.path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(body)
                if on_progress is not None:
                    on_progress(done, len(self.files))
            self._swap_in(staging)
        finally:
            shutil.rmtree(staging, ignore_errors=True)

    def _fetch_one(self, fetch: Fetch, file: ExampleFile, url: str) -> bytes:
        try:
            body = fetch(url)
        except OSError as exc:
            raise Refusal(f"Could not download {file.path} from {url}: {exc}") from exc
        if len(body) == file.size:
            return body
        if body.startswith(b"version https://git-lfs"):
            raise Refusal(
                f"{file.path} is stored in Git LFS, which a raw URL does not serve; "
                f"the examples of {self.library} cannot be downloaded."
            )
        raise Refusal(f"{file.path} arrived with {len(body)} bytes instead of {file.size} from {url}.")

    def _swap_in(self, staging: Path) -> None:
        """Move the staged files over the folder, drop the old release's leftovers, stamp it."""
        old = read_stamp(self.folder)
        self.folder.mkdir(parents=True, exist_ok=True)
        if old is not None:
            current = {file.path for file in self.files}
            for file in old.files:
                if file.path not in current:
                    (self.folder / PurePosixPath(file.path)).unlink(missing_ok=True)
        for source in sorted(path for path in staging.rglob("*") if path.is_file()):
            target = self.folder / source.relative_to(staging)
            target.parent.mkdir(parents=True, exist_ok=True)
            source.replace(target)
        (self.folder / ".gitignore").write_text(_GITIGNORE, encoding="utf-8")
        (self.folder / STAMP_FILE).write_text(self._stamp_json(), encoding="utf-8")

    def _stamp_json(self) -> str:
        data = {
            "schema": STAMP_SCHEMA,
            "library": self.library,
            "version": self.version,
            "source": {
                "origin": self.source.origin,
                "ref": self.source.ref,
                "path": self.source.path,
                "examples": self.source.examples,
            },
            "files": [{"path": file.path, "size": file.size} for file in self.files],
        }
        return json.dumps(data, indent=2, sort_keys=True) + "\n"


def example_download(
    library_folder: str | Path, examples_root: Path | None = None
) -> ExampleDownload | None:
    """Return the download of the examples of the library in module folder *library_folder*.

    Args:
        library_folder: The library's module folder, which holds its ``docs/index.json``.
        examples_root: Where the files go below; the Examples volume of the open project
            when omitted.

    Returns:
        ``None`` when there is nothing to download: no index, no example files, no open
        project, or the index names no origin, tag or example folder, or its host has no
        provider.
    """
    if examples_root is None:
        try:
            examples_root = volume_location(EXAMPLES_KEY)
        except VolumeError:
            return None  # No project is open: there is no Examples volume to download into.
    index = read_index(library_folder)
    if index is None or not index.files:
        return None
    return _plan(index, examples_root)


def read_stamp(folder: Path) -> ExampleStamp | None:
    """Return the stamp in *folder*, or ``None`` when it has none or it cannot be read (logged)."""
    path = folder / STAMP_FILE
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return _stamp_from_json(data)
    except (OSError, ValueError) as exc:
        logger.warning("Ignoring the examples stamp %s: %s", path, exc)
        return None


def newer_download(folder: Path, version: str) -> str:
    """Return the release of the download in *folder* when it is newer than *version*, else ``""``.

    An older library's project then sees examples that may use what it lacks.
    """
    stamp = read_stamp(folder)
    return stamp.version if stamp is not None and _compare(stamp.version, version) > 0 else ""


def _plan(index: IndexFile, examples_root: Path) -> ExampleDownload | None:
    source = index.source
    if not (source.origin and source.ref and source.examples):
        return None
    provider = resolve_host(urlparse(source.origin).hostname or "")
    parsed = provider.parse_origin(source.origin) if provider is not None else None
    if provider is None or parsed is None:
        return None
    owner, repo = parsed
    prefix = source.examples.rstrip("/")
    # An index written before outputs/ was left out may still list what a graph wrote there.
    files = tuple(file for file in index.files if PurePosixPath(file.path).parts[:1] != (OUTPUTS_FOLDER,))
    return ExampleDownload(
        library=index.library,
        version=index.version,
        source=source,
        folder=examples_root / PurePosixPath(prefix).name,
        files=files,
        urls=tuple(provider.raw_url(owner, repo, source.ref, f"{prefix}/{file.path}") for file in files),
    )


def _stamp_from_json(data: Any) -> ExampleStamp:
    if not isinstance(data, dict) or data.get("schema") != STAMP_SCHEMA:
        raise ValueError(f"not an examples stamp of schema {STAMP_SCHEMA}")
    raw_source = data.get("source")
    source: dict[str, Any] = raw_source if isinstance(raw_source, dict) else {}
    files = tuple(
        ExampleFile(str(entry["path"]), int(entry["size"]))
        for entry in data.get("files", [])
        if isinstance(entry, dict)
        and isinstance(entry.get("path"), str)
        and isinstance(entry.get("size"), int)
    )
    return ExampleStamp(
        library=str(data.get("library", "")),
        version=str(data.get("version", "")),
        source=IndexSource(
            **{name: str(source.get(name, "")) for name in ("origin", "ref", "path", "examples")}
        ),
        files=files,
    )


def _compare(left: str, right: str) -> int:
    """-1, 0 or 1 as version *left* is older, the same or newer than *right*.

    Versions that do not parse compare equal only when their text is.
    """
    try:
        a, b = Version(left), Version(right)
    except InvalidVersion:
        return 0 if left == right else -1
    return (a > b) - (a < b)


def _fetch(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=_TIMEOUT_S) as response:
        return response.read()
