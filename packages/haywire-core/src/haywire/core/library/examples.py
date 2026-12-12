"""A library's examples: the graphs in its folder of the Examples volume, read without loading them.

A library keeps its examples in its project at ``examples/<haybale-name>/``: ``.haywire``
graphs anywhere below it, and the files they use (under ``assets/`` by convention). A graph
refers to those files through the Examples volume (``EXAMPLES_KEY``), so the folder works
wherever it is copied to. ``haywire docs`` lists the examples in the library's index, and the
share preflight refuses an example that would not work for someone who installs the library
(see :func:`example_problems`).
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from haywire.core.library.dep_edit import norm_dep, read_dependencies
from haywire.core.library.haybale_toml import read_raw
from haywire.core.marketstall.requirement import dependency_name
from haywire.core.volumes.keys import EXAMPLES_KEY, volume_owner

__all__ = [
    "EXAMPLES_FOLDER",
    "EXAMPLE_SUFFIX",
    "ExampleFile",
    "ExampleGraph",
    "allowed_libraries",
    "default_examples_path",
    "example_problems",
    "examples_folder",
    "read_example",
    "scan_examples",
]

EXAMPLES_FOLDER = "examples"
"""The project folder the Examples volume stands for."""

EXAMPLE_SUFFIX = ".haywire"

#: The library every graph may use: the framework's builtin nodes.
_BUILTIN_LIBRARY = "haywire-core"


@dataclass(frozen=True)
class ExampleGraph:
    """What one example graph uses, read from its file.

    Attributes:
        path: The graph's path below the library's example folder, POSIX style
            (``"blur.haywire"``, ``"audio/mixer.haywire"``).
        uses: Every registry key the graph places, with the ids of its ports that an edge
            connects, sorted. Subgraphs are included.
        volume_paths: Every ``(volume key, relative)`` location a node of the graph stores,
            leaving out empty paths.
    """

    path: str
    label: str
    description: str
    uses: dict[str, list[str]] = field(default_factory=dict)
    volume_paths: list[tuple[str, str]] = field(default_factory=list)

    @property
    def libraries(self) -> list[str]:
        """The ids of the libraries whose nodes the graph places, sorted."""
        return sorted({key.split(":", 1)[0] for key in self.uses})


@dataclass(frozen=True)
class ExampleFile:
    """One file of a library's example folder: its path below the folder (POSIX) and its size in bytes."""

    path: str
    size: int


def default_examples_path(haybale_name: str) -> str:
    """Return the project-relative example folder of the library *haybale_name*: ``examples/<name>/``."""
    return f"{EXAMPLES_FOLDER}/{haybale_name}/"


def examples_folder(project_root: Path, module_dir: Path, haybale_name: str) -> Path | None:
    """Return the library's example folder on disk, or ``None`` when it has none.

    The folder is the ``examples_path`` the library's ``haybale.toml`` declares, relative to
    *project_root*; without one, ``examples/<haybale_name>/`` when it exists.
    """
    declared = read_raw(module_dir).get("examples_path")
    relative = declared if isinstance(declared, str) and declared else default_examples_path(haybale_name)
    folder = project_root / relative.strip("/")
    return folder if folder.is_dir() else None


def read_example(file: Path, folder: Path) -> ExampleGraph:
    """Read the example graph *file*, which lies below *folder*, without loading it.

    Raises:
        OSError: If the file cannot be read.
        ValueError: If it is not a graph file (not JSON, or not an object).
    """
    try:
        data = json.loads(file.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"{file} is not a graph file: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"{file} is not a graph file")
    uses: dict[str, set[str]] = {}
    volume_paths: set[tuple[str, str]] = set()
    for graph in _graphs(data):
        keys = _collect_nodes(graph, uses, volume_paths)
        _collect_wired_ports(graph, keys, uses)
    values = data.get("meta", {}).get("values", {}) if isinstance(data.get("meta"), dict) else {}
    return ExampleGraph(
        path=file.relative_to(folder).as_posix(),
        label=str(values.get("label", "") or "") if isinstance(values, dict) else "",
        description=str(values.get("description", "") or "") if isinstance(values, dict) else "",
        uses={key: sorted(ports) for key, ports in sorted(uses.items())},
        volume_paths=sorted(volume_paths),
    )


def scan_examples(folder: Path) -> tuple[list[ExampleGraph], list[ExampleFile], list[str]]:
    """Read every example graph and list every file below *folder*.

    Hidden files and folders (a leading ``.``) are skipped.

    Returns:
        The example graphs sorted by path, every file with its size sorted by path, and one
        line per graph that could not be read.
    """
    graphs: list[ExampleGraph] = []
    files: list[ExampleFile] = []
    problems: list[str] = []
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if not path.is_file() or any(part.startswith(".") for part in relative.parts):
            continue
        files.append(ExampleFile(relative.as_posix(), path.stat().st_size))
        if path.suffix != EXAMPLE_SUFFIX:
            continue
        try:
            graphs.append(read_example(path, folder))
        except (OSError, ValueError) as exc:
            problems.append(f"example {relative.as_posix()} cannot be read: {exc}")
    return graphs, files, problems


def allowed_libraries(library_id: str, package_root: Path | None) -> set[str]:
    """Return the normalized ids of the libraries an example of *library_id* may use.

    The library itself, the builtin library, and every ``[project]`` dependency of the
    package at *package_root* (none when it is ``None`` or has no readable ``pyproject.toml``).
    """
    allowed = {norm_dep(library_id), norm_dep(_BUILTIN_LIBRARY)}
    if package_root is None:
        return allowed
    try:
        declared = read_dependencies(package_root)
    except (OSError, ValueError):
        # A package without a readable pyproject declares no dependencies.
        declared = []
    return allowed | {norm_dep(dependency_name(entry)) for entry in declared}


def example_problems(example: ExampleGraph, haybale_name: str, allowed: set[str]) -> list[str]:
    """Return why *example* would not work for someone who installs the library, one line each.

    An example may place only nodes of the libraries in *allowed* (see
    :func:`allowed_libraries`), and may refer only to its library's own folder of the Examples
    volume (``<haybale_name>/…``) or to a library's volume. The project volume and a user's
    volumes do not exist on another machine.
    """
    problems = [
        f"example {example.path} uses {library}, which the library does not depend on"
        for library in example.libraries
        if norm_dep(library) not in allowed
    ]
    for volume, relative in example.volume_paths:
        if _travels(volume, relative, haybale_name):
            continue
        problems.append(
            f"example {example.path} refers to {volume} {relative!r},"
            " which does not exist where the library is installed"
        )
    return problems


def _travels(volume: str, relative: str, haybale_name: str) -> bool:
    if volume == EXAMPLES_KEY:
        return relative.startswith(f"{haybale_name}/")
    owner = volume_owner(volume)
    return owner not in ("user", _BUILTIN_LIBRARY)


def _graphs(data: dict[str, Any]) -> Iterator[dict[str, Any]]:
    """The graph and every subgraph in it, depth first."""
    yield data
    subgraphs = data.get("subgraphs")
    if isinstance(subgraphs, dict):
        for sub in subgraphs.values():
            if isinstance(sub, dict):
                yield from _graphs(sub)


def _collect_nodes(
    graph: dict[str, Any], uses: dict[str, set[str]], volume_paths: set[tuple[str, str]]
) -> dict[str, str]:
    """Add the graph's node keys and stored locations; return node id → registry key."""
    keys: dict[str, str] = {}
    nodes = graph.get("nodes")
    for node_id, node in nodes.items() if isinstance(nodes, dict) else ():
        if not isinstance(node, dict) or not isinstance(node.get("registry_key"), str):
            continue
        key = node["registry_key"]
        keys[str(node.get("node_id", node_id))] = key
        uses.setdefault(key, set())
        volume_paths.update(_volume_paths(node.get("node_data")))
    return keys


def _collect_wired_ports(graph: dict[str, Any], keys: dict[str, str], uses: dict[str, set[str]]) -> None:
    edges = graph.get("edges")
    for edge in edges.values() if isinstance(edges, dict) else edges if isinstance(edges, list) else ():
        if not isinstance(edge, dict):
            continue
        for node_field, port_field in (
            ("source_node_id", "outlet_port_id"),
            ("sink_node_id", "inlet_port_id"),
        ):
            key = keys.get(str(edge.get(node_field)))
            port = edge.get(port_field)
            if key is not None and isinstance(port, str):
                uses[key].add(port)


def _volume_paths(value: Any) -> Iterator[tuple[str, str]]:
    """Every non-empty ``{"volume", "relative"}`` value below *value*, skipping port declarations."""
    if isinstance(value, dict):
        volume, relative = value.get("volume"), value.get("relative")
        if isinstance(volume, str) and isinstance(relative, str):
            if relative:
                yield volume, relative
            return
        for name, child in value.items():
            # A port's ``kwargs`` is its declaration (the type's default), not a value the graph stores.
            if name != "kwargs":
                yield from _volume_paths(child)
    elif isinstance(value, list):
        for child in value:
            yield from _volume_paths(child)
