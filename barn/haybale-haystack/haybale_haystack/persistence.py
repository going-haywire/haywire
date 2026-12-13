"""Persistence — free functions for per-haystack TOML I/O.

Serializes/deserializes named haystacks to/from ``<workspace>/haystacks/*.toml``;
HaystackState holds the in-memory registry. Each TOML file is one named haystack —
a list of per-graph entries to restore together, plus optional active-graph metadata.

TOML schema
-----------

    [haystack]
    name = "default"
    active_volume = "haywire-core:volume:examples"   # optional, with active_graph
    active_graph  = "haybale-image/blur.haywire"     # optional

    [[graphs]]
    volume  = "haywire-core:volume:project"          # the volume key
    path    = "graphs/foo.haywire"                   # the path inside the volume
    execute = false

    [graphs.run]                                     # optional; omitted when all values are defaults
    autorestart = true

Notes:
    - A graph is stored as a volume path, so a haystack opens wherever its volumes are.
      Without ``volume`` (a haystack written before volumes), ``path`` is relative to the
      project folder, or absolute. A graph outside every volume is written with its
      absolute ``path`` and no ``volume``: it opens only on this machine.
    - The project uses the ``toml`` package (both reads and writes); ``tomli`` /
      ``tomli_w`` would need every caller changed.
"""

from __future__ import annotations

import logging
from pathlib import Path

import toml

from haywire.api import VolumeError, VolumePath, resolve_volume_path, volume_path_of

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def haystack_dir(workspace_root: Path) -> Path:
    """Return the ``haystacks/`` directory inside *workspace_root*."""
    return workspace_root / "haystacks"


def haystack_path(workspace_root: Path, name: str) -> Path:
    """Return the absolute path for a named haystack TOML file."""
    return haystack_dir(workspace_root) / f"{name}.toml"


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def stored_path(path: Path) -> dict[str, str]:
    """Return how the haystack file stores the graph at the absolute *path*.

    ``{"volume": <key>, "path": <relative>}`` inside a volume (see ``volume_path_of``);
    ``{"path": <absolute>}`` outside every volume.
    """
    found = volume_path_of(path)
    if found is None:
        return {"path": str(path)}
    return {"volume": found.volume, "path": found.relative}


def stored_location(volume: str | None, path: str, workspace_root: Path) -> Path:
    """Return where the graph a haystack file stores as *volume* and *path* is on this machine.

    Without *volume*, *path* is absolute or relative to *workspace_root*.

    Raises:
        VolumeError: If the volume is not on this machine, or *path* leaves it.
    """
    if volume:
        return resolve_volume_path(VolumePath(volume, path))
    return workspace_root / path


def list_haystacks(workspace_root: Path) -> list[str]:
    """Return a sorted list of haystack names available in *workspace_root*.

    Args:
        workspace_root: Root directory of the Haywire workspace.

    Returns:
        Sorted list of haystack name strings (stems of ``*.toml`` files in
        ``<workspace_root>/haystacks/``).
    """
    d = haystack_dir(workspace_root)
    if not d.exists():
        return []
    return sorted(p.stem for p in d.glob("*.toml"))


def dump_haystack(
    state,
    workspace_root: Path,
    name: str,
    active_path: Path | None = None,
) -> Path:
    """Serialize the current set of open graphs to a haystack TOML file.

    Only file-backed entries (``entry.path is not None``) are written.
    Entries without a path (untitled / never-saved) are silently skipped.

    The written format is a top-level ``[haystack]`` section with optional
    ``active_volume`` and ``active_graph`` keys, and a ``[[graphs]]`` array of
    tables; each graph is stored as :func:`stored_path` gives it.

    Args:
        state:          Object with an ``all_entries()`` method returning an
                        iterable of ``GraphEntry`` instances.
        workspace_root: The project folder, which holds ``haystacks/``.
        name:           Haystack name (also used as the TOML filename stem).
        active_path:    Absolute path of the currently active graph, or None;
                        ``load_haystack`` returns it again.

    Returns:
        The ``Path`` to the written haystack file.
    """
    target = haystack_path(workspace_root, name)
    target.parent.mkdir(parents=True, exist_ok=True)

    # Build graph entries — only saved (file-backed) graphs that are members of
    # the haystack. A macro document is open beside the set, not in it.
    graphs_list = []
    for entry in state.all_entries():
        if entry.path is None:
            continue
        if not entry.kind.is_haystack_member():
            continue
        run_dict = entry.run_settings._to_dict()
        entry_dict: dict = {**stored_path(entry.path), "execute": entry.is_executing}
        # run_dict is always the {"values", "promoted"} shape (never falsy on its
        # own) — only write the "run" table when there's actually a non-default
        # value or an active promotion to persist.
        if run_dict["values"] or run_dict["promoted"]:
            entry_dict["run"] = run_dict
        graphs_list.append(entry_dict)

    haystack_meta: dict = {"name": name}
    if active_path is not None:
        active = stored_path(active_path)
        if "volume" in active:
            haystack_meta["active_volume"] = active["volume"]
        haystack_meta["active_graph"] = active["path"]

    data: dict = {
        "haystack": haystack_meta,
        "graphs": graphs_list,
    }

    target.write_text(toml.dumps(data))
    logger.info(f"Haystack '{name}' saved to {target} ({len(graphs_list)} graphs)")
    return target


def load_haystack(
    state,
    workspace_root: Path,
    name: str,
) -> Path | None:
    """Load a named haystack TOML file and open each listed graph.

    Graphs listed in the TOML that no longer exist on disk, or whose volume is not
    on this machine, are skipped with a warning (see :func:`stored_location`).
    Graphs marked ``execute = true`` have ``start_execution()`` called on their
    entry after opening.

    This function does **not** clear existing entries — that side effect belongs
    to the caller (``HaystackState``), keeping persistence.py a pure I/O helper.

    Args:
        state:          Object with an ``open_graph(path: Path) -> GraphEntry``
                        method.
        workspace_root: The project folder, which holds ``haystacks/``.
        name:           Haystack name (filename stem in ``haystacks/``).

    Returns:
        The absolute ``Path`` of the active graph if one was stored and its volume
        is here, otherwise ``None``.  Returns ``None`` (rather than raising) if the file is
        missing — the caller decides whether that is an error.
    """
    source = haystack_path(workspace_root, name)
    if not source.exists():
        logger.warning(f"Haystack '{name}' not found at {source}")
        return None

    data = toml.loads(source.read_text())
    haystack_meta = data.get("haystack", {})
    active_graph_rel: str | None = haystack_meta.get("active_graph")
    graphs_data = data.get("graphs", [])

    for gd in graphs_data:
        rel_path = gd.get("path")
        if not rel_path:
            continue
        try:
            abs_path = stored_location(gd.get("volume"), rel_path, workspace_root)
        except VolumeError as exc:
            logger.warning(f"Haystack '{name}': skipping graph {rel_path!r}: {exc}")
            continue
        if not abs_path.exists():
            logger.warning(f"Haystack '{name}': skipping missing graph: {abs_path}")
            continue
        try:
            entry = state.open_graph(abs_path)
            entry.run_settings._from_dict(gd.get("run", {}))
            if gd.get("execute", False):
                compile_result = entry.start_execution()
                if not compile_result.ok:
                    logger.warning(
                        f"Haystack '{name}': autostart failed for {abs_path}: {compile_result.error}"
                    )
        except Exception as exc:
            logger.error(f"Haystack '{name}': error loading {abs_path}: {exc}")

    logger.info(f"Haystack '{name}' loaded from {source} ({len(graphs_data)} entries in file)")

    if active_graph_rel is None:
        return None
    try:
        return stored_location(haystack_meta.get("active_volume"), active_graph_rel, workspace_root)
    except VolumeError:
        return None  # The active graph's volume is not here; no graph is made active.


def delete_haystack(workspace_root: Path, name: str) -> bool:
    """Delete a named haystack TOML file.

    Args:
        workspace_root: Root directory of the Haywire workspace.
        name:           Haystack name (filename stem).

    Returns:
        ``True`` if the file existed and was removed, ``False`` otherwise.
    """
    target = haystack_path(workspace_root, name)
    if not target.exists():
        return False
    target.unlink()
    logger.info(f"Haystack '{name}' deleted")
    return True


def rename_haystack(workspace_root: Path, old_name: str, new_name: str) -> bool:
    """Rename a haystack file on disk, updating the ``name`` field inside.

    Refuses to overwrite an existing file with *new_name*.

    Args:
        workspace_root: Root directory of the Haywire workspace.
        old_name:       Current haystack name (filename stem).
        new_name:       Desired new name (filename stem).

    Returns:
        ``True`` if the rename succeeded, ``False`` otherwise.
    """
    src = haystack_path(workspace_root, old_name)
    dst = haystack_path(workspace_root, new_name)
    if not src.exists():
        return False
    if dst.exists():
        return False  # refuse to overwrite

    try:
        src.rename(dst)
    except OSError:
        return False

    # Update the stored name inside the TOML (best-effort)
    try:
        data = toml.loads(dst.read_text())
        if "haystack" in data:
            data["haystack"]["name"] = new_name
            dst.write_text(toml.dumps(data))
    except Exception:
        # The file rename succeeded; only the name stored inside it is stale.
        logger.warning("haystack %r renamed, but its stored name was not updated", new_name, exc_info=True)

    logger.info(f"Haystack '{old_name}' renamed to '{new_name}'")
    return True
