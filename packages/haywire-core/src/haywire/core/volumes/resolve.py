"""Resolving a :class:`~haywire.core.volumes.VolumePath` to a path on this machine; volume status."""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path, PurePosixPath, PureWindowsPath

from haywire.core.volumes.keys import BUILT_IN_KEYS, EXAMPLES_KEY, volume_owner
from haywire.core.volumes.store import VolumeStore, get_volume_store
from haywire.core.volumes.value import VolumePath

__all__ = [
    "VolumeError",
    "VolumeEscapeError",
    "VolumeStatus",
    "VolumeUndefinedError",
    "list_volumes",
    "volume_location",
    "resolve_volume_path",
    "volume_path_of",
]


class VolumeError(Exception):
    """Base class for volume resolution errors."""


class VolumeUndefinedError(VolumeError):
    """The volume has no location on this machine."""

    def __init__(self, volume: str) -> None:
        super().__init__(f"volume '{volume}' is not defined on this machine")
        self.volume = volume


class VolumeEscapeError(VolumeError):
    """A volume path resolves outside its volume."""

    def __init__(self, path: VolumePath, reason: str) -> None:
        super().__init__(f"{path} escapes its volume: {reason}")
        self.path = path
        self.reason = reason


def volume_location(key: str, store: VolumeStore | None = None) -> Path:
    """Return the root of volume *key*; never creates it.

    The project volume is the open project's folder; every other volume's root is
    its location in the volumes file.

    Raises:
        VolumeUndefinedError: If there is no volume *key* on this machine, or *key*
            is the project volume and no project is open.
    """
    entry = (store if store is not None else get_volume_store()).entry(key)
    if entry is None or entry.location is None:
        raise VolumeUndefinedError(key)
    return entry.location


def resolve_volume_path(path: VolumePath, store: VolumeStore | None = None) -> Path:
    """Return where *path* is on this machine: its volume's location joined with ``relative``.

    In the Examples volume, ``<haybale-name>/…`` for a library of the open project resolves
    into that library's ``examples_path`` (see ``project_examples_folder``), where its
    examples are kept; every other path into the volume's location.

    The location is used as configured, even when it is a symlink. A symlink inside
    the volume is followed only to check that it stays inside; the returned path
    keeps it. Never creates anything; the path need not exist.

    Raises:
        VolumeUndefinedError: If the volume has no location.
        VolumeEscapeError: If ``relative`` is not a string, contains a NUL byte or a
            ``..`` segment, is absolute, or resolves outside the volume (a symlink).
        VolumeError: If the path cannot be resolved (a symlink loop, an OS error).
    """
    root = volume_location(path.volume, store)
    relative = path.relative
    if not isinstance(relative, str):
        raise VolumeEscapeError(path, f"relative path {relative!r} is not a string")
    if "\0" in relative:
        raise VolumeEscapeError(path, "relative path contains a NUL byte")
    if PurePosixPath(relative).is_absolute() or PureWindowsPath(relative).drive:
        raise VolumeEscapeError(path, f"{relative!r} is an absolute path")
    parts = PurePosixPath(relative).parts
    if ".." in parts:
        raise VolumeEscapeError(path, "'..' is not allowed in a volume path")
    if path.volume == EXAMPLES_KEY and parts:
        folder = _project_examples_folder(parts[0])
        if folder is not None:
            root, parts = folder, parts[1:]
    target = root.joinpath(*parts)
    if not _has_symlink(root, parts):
        return target
    try:
        real_root = root.resolve()
        if target.resolve().is_relative_to(real_root):
            return target
        reason = _escape_reason(real_root, root, parts)
    except (OSError, RuntimeError) as exc:
        # Symlink loop: RuntimeError on Python 3.12, OSError from 3.13 on.
        raise VolumeError(f"{path} cannot be resolved: {exc}") from exc
    raise VolumeEscapeError(path, reason)


def volume_path_of(path: Path, store: VolumeStore | None = None) -> VolumePath | None:
    """Return *path* as a path inside the volume that holds it, or ``None`` when no volume does.

    *path* is an absolute path on this machine. When several volumes hold it (the Examples
    volume inside the project folder), the one whose location is deepest wins; between two
    at the same location, the first in :func:`list_volumes` order. A project library's
    example folder counts as ``<haybale-name>/`` of the Examples volume, as
    :func:`resolve_volume_path` resolves it. Symlinks in *path* and
    in the locations are resolved for the comparison. A volume with no location is skipped.

    Example::

        volume_path_of(project / "graphs" / "a.haywire")      # VolumePath(PROJECT_KEY, "graphs/a.haywire")
        volume_path_of(project / "examples" / "x.haywire")    # VolumePath(EXAMPLES_KEY, "x.haywire")
        volume_path_of(Path("/elsewhere/a.haywire"))          # None
    """
    try:
        target = path.resolve()
    except (OSError, RuntimeError):
        return None
    roots: list[tuple[Path, str, str]] = [
        (entry.location, entry.key, "")
        for entry in (store if store is not None else get_volume_store()).entries()
        if entry.location is not None
    ]
    roots.extend((folder, EXAMPLES_KEY, name) for name, folder in _project_example_folders())
    best: tuple[int, VolumePath] | None = None
    for location, key, prefix in roots:
        try:
            root = location.resolve()
        except (OSError, RuntimeError):
            continue
        if not target.is_relative_to(root):
            continue
        depth = len(root.parts)
        if best is None or depth > best[0]:
            inside = target.relative_to(root).as_posix()
            relative = "/".join(part for part in (prefix, inside) if part and part != ".")
            best = (depth, VolumePath(key, relative))
    return best[1] if best is not None else None


def _project_examples_folder(haybale_name: str) -> Path | None:
    """Where the open project's library *haybale_name* keeps its examples; ``None`` without one."""
    # cycle: the library system imports the types, which import this package
    from haywire.core.di.config import get_library_system
    from haywire.core.di.context import get_workspace_root
    from haywire.core.library.examples import project_examples_folder

    try:
        registry = get_library_system().get_library_registry()
        project_root = get_workspace_root()
    except RuntimeError:
        return None  # No project or no library system: no project library to look for.
    return project_examples_folder(registry, project_root, haybale_name)


def _project_example_folders() -> list[tuple[str, Path]]:
    """Each library of the open project with the folder it keeps its examples in."""
    # cycle: the library system imports the types, which import this package
    from haywire.core.di.config import get_library_system
    from haywire.core.di.context import get_workspace_root
    from haywire.core.library.examples import example_targets

    try:
        registry = get_library_system().get_library_registry()
        project_root = get_workspace_root()
    except RuntimeError:
        return []  # No project or no library system: no project library to look for.
    return [(target.haybale_name, target.folder) for target in example_targets(registry, project_root)]


def _has_symlink(root: Path, parts: tuple[str, ...]) -> bool:
    """True if a component of ``root/parts`` below *root* is a symlink.

    Stops at the first component that cannot be read: what does not exist cannot be
    a link, and what cannot be looked at cannot be opened through either.
    """
    current = str(root)
    for part in parts:
        current = os.path.join(current, part)
        try:
            if stat.S_ISLNK(os.lstat(current).st_mode):
                return True
        except OSError:
            return False
    return False


def _escape_reason(real_root: Path, root: Path, parts: tuple[str, ...]) -> str:
    """Name the first component whose resolved prefix leaves the root."""
    current = root
    for index, part in enumerate(parts):
        current = current / part
        if not current.resolve().is_relative_to(real_root):
            prefix = "/".join(parts[: index + 1])
            if current.is_symlink():
                return f"'{prefix}' is a symlink pointing outside the volume"
            return f"'{prefix}' leads outside the volume"
    return "path leads outside the volume"


@dataclass(frozen=True)
class VolumeStatus:
    """A volume as people see it on this machine.

    ``location`` is ``None`` when it has none (the project volume with no project
    open); ``exists`` says whether the folder is there; ``editable`` is ``False``
    only for the project volume; ``suggested`` is the location a library volume
    resets to (see ``VolumeStore.reset``), ``None`` when there is none; ``owner`` is
    the key's owner part (see :func:`~haywire.core.volumes.keys.volume_owner`).
    """

    key: str
    label: str
    description: str
    location: Path | None
    exists: bool
    editable: bool
    suggested: Path | None = None
    owner: str = ""


def list_volumes(store: VolumeStore | None = None) -> list[VolumeStatus]:
    """Return every volume on this machine: the project and Examples volumes first, the rest sorted by label.

    Read-only: it never creates a folder or writes the volumes file. A library offers
    volumes from it, as a picker::

        options = {s.key: f"{s.label} ({s.owner})" for s in list_volumes() if s.exists}
    """
    store = store if store is not None else get_volume_store()
    result: list[VolumeStatus] = []
    for entry in store.entries():
        try:
            exists = entry.location is not None and entry.location.exists()
        except OSError:
            exists = False
        result.append(
            VolumeStatus(
                key=entry.key,
                label=entry.label,
                description=entry.description,
                location=entry.location,
                exists=exists,
                editable=entry.key not in BUILT_IN_KEYS,
                suggested=entry.suggested,
                owner=volume_owner(entry.key),
            )
        )
    return result
