"""A library's examples: the graphs in its folder of the Examples volume, read without loading them.

A library keeps its examples in its project at ``examples/<haybale-name>/``: ``.haywire``
graphs anywhere below it, and the files they use (under ``assets/`` by convention). A graph
refers to those files through the Examples volume (``EXAMPLES_KEY``), so the folder works
wherever it is copied to. What a graph writes goes to ``outputs/`` (:data:`OUTPUTS_FOLDER`),
which travels with no download, share or index: it is made on the machine that runs the
graph. ``haywire docs`` lists the examples in the library's index, and the share preflight
refuses an example that would not work for someone who installs the library
(see :func:`example_problems`).
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from haywire.core.library.dep_edit import norm_dep, read_dependencies
from haywire.core.library.haybale_toml import read_raw
from haywire.core.marketstall.requirement import dependency_name
from haywire.core.types.enums import PortType
from haywire.core.volumes.keys import EXAMPLES_KEY, volume_owner

if TYPE_CHECKING:
    from haywire.core.library.registry import LibraryRegistry

logger = logging.getLogger(__name__)

__all__ = [
    "EXAMPLES_FOLDER",
    "EXAMPLE_SUFFIX",
    "OUTPUTS_FOLDER",
    "ExampleFile",
    "ExampleGraph",
    "ExampleShelf",
    "ExampleTarget",
    "LocalExample",
    "allowed_libraries",
    "check_example",
    "default_examples_path",
    "example_problems",
    "example_targets",
    "examples_folder",
    "library_examples_folder",
    "project_examples_folder",
    "read_example",
    "scan_examples",
]

EXAMPLES_FOLDER = "examples"
"""The project folder the Examples volume stands for unless a volumes file moves it."""

EXAMPLE_SUFFIX = ".haywire"

OUTPUTS_FOLDER = "outputs"
"""The folder of a library's examples that its graphs write to: never listed, shared or downloaded."""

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
        volume_paths: Every ``(volume key, relative)`` location a node of the graph sets (an
            inlet, a setting), leaving out empty paths and the values a run left on an outlet.
        author: Who wrote the graph, from its metadata; empty when not set.
        version: The graph's own version, from its metadata (not the library's); empty when
            not set.
    """

    path: str
    label: str
    description: str
    uses: dict[str, list[str]] = field(default_factory=dict)
    volume_paths: list[tuple[str, str]] = field(default_factory=list)
    author: str = ""
    version: str = ""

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


def library_examples_folder(project_root: Path, module_dir: Path, haybale_name: str) -> Path:
    """Return where the library keeps its examples in its project, whether or not the folder exists.

    The folder is the ``examples_path`` the library's ``haybale.toml`` declares, relative to
    *project_root*; without one, ``examples/<haybale_name>/``.
    """
    declared = read_raw(module_dir).get("examples_path")
    relative = declared if isinstance(declared, str) and declared else default_examples_path(haybale_name)
    return project_root / relative.strip("/")


def examples_folder(project_root: Path, module_dir: Path, haybale_name: str) -> Path | None:
    """Return the library's example folder on disk, or ``None`` when it has none.

    See :func:`library_examples_folder`.
    """
    folder = library_examples_folder(project_root, module_dir, haybale_name)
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
        label=_meta(values, "label"),
        description=_meta(values, "description"),
        uses={key: sorted(ports) for key, ports in sorted(uses.items())},
        volume_paths=sorted(volume_paths),
        author=_meta(values, "author"),
        version=_meta(values, "version"),
    )


def scan_examples(folder: Path) -> tuple[list[ExampleGraph], list[ExampleFile], list[str]]:
    """Read every example graph and list every file below *folder*.

    Hidden files and folders (a leading ``.``) are skipped, and so is :data:`OUTPUTS_FOLDER`,
    what the graphs wrote.

    Returns:
        The example graphs sorted by path, every file with its size sorted by path, and one
        line per graph that could not be read.
    """
    graphs: list[ExampleGraph] = []
    files: list[ExampleFile] = []
    problems: list[str] = []
    for path in sorted(folder.rglob("*")):
        relative = path.relative_to(folder)
        if not path.is_file() or _skipped(relative):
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


def example_problems(
    example: ExampleGraph, haybale_name: str, allowed: set[str], folder: Path | None = None
) -> list[str]:
    """Return why *example* would not work for someone who installs the library, one line each.

    An example may place only nodes of the libraries in *allowed* (see
    :func:`allowed_libraries`), and may refer only to its library's own folder of the Examples
    volume (``<haybale_name>/…``) or to a library's volume. The project volume and a user's
    volumes do not exist on another machine. With *folder*, the library's example folder, a
    path into that folder must also name a file or folder that is there, or it would not
    travel with the download; a path into its :data:`OUTPUTS_FOLDER` need not, since the graph
    writes it.
    """
    problems = [
        f"example {example.path} uses {library}, which the library does not depend on"
        for library in example.libraries
        if norm_dep(library) not in allowed
    ]
    for volume, relative in example.volume_paths:
        if not _travels(volume, relative, haybale_name):
            problems.append(
                f"example {example.path} refers to {volume} {relative!r},"
                " which does not exist where the library is installed"
            )
        elif volume == EXAMPLES_KEY and folder is not None:
            inside = relative.removeprefix(f"{haybale_name}/")
            if not _is_output(inside) and not (folder / inside).exists():
                problems.append(f"example {example.path} refers to {relative!r}, which is not in {folder}")
    return problems


def check_example(
    file: Path, folder: Path, library_id: str, haybale_name: str, package_root: Path | None
) -> list[str]:
    """Return why the example *file* would not work for someone who installs the library, one line each.

    The check ``haywire docs`` and the share preflight run (:func:`example_problems`), for one
    file in the library's example *folder*.

    Raises:
        OSError: If the file cannot be read.
        ValueError: If it is not a graph file.
    """
    example = read_example(file, folder)
    return example_problems(example, haybale_name, allowed_libraries(library_id, package_root), folder)


@dataclass(frozen=True)
class LocalExample:
    """An example graph on this machine.

    Attributes:
        library: The id of the library whose example folder holds it.
        file: The graph file.
        graph: What the graph places and wires, read from the file.
        newer_version: The release a downloaded folder came from when it is newer than the
            installed library (its examples may use what this version lacks); empty otherwise.
    """

    library: str
    file: Path
    graph: ExampleGraph
    newer_version: str = ""


class ExampleShelf:
    """The example graphs of folders on disk, each folder read again only when a file in it changed.

    Example::

        shelf = ExampleShelf()
        graphs = shelf.graphs(project_root / "examples" / "haybale-image")
    """

    def __init__(self) -> None:
        """Start with nothing read."""
        self._read: dict[Path, tuple[tuple[tuple[str, int, int], ...], list[ExampleGraph]]] = {}

    def graphs(self, folder: Path) -> list[ExampleGraph]:
        """Return the example graphs below *folder* (none when it does not exist), sorted by path.

        A graph that cannot be read is left out (logged).
        """
        if not folder.is_dir():
            self._read.pop(folder, None)
            return []
        signature = _signature(folder)
        cached = self._read.get(folder)
        if cached is not None and cached[0] == signature:
            return cached[1]
        graphs, _files, problems = scan_examples(folder)
        for problem in problems:
            logger.warning("%s", problem)
        self._read[folder] = (signature, graphs)
        return graphs


def _signature(folder: Path) -> tuple[tuple[str, int, int], ...]:
    """Every file :func:`scan_examples` lists below *folder*, with its modification time and size."""
    entries: list[tuple[str, int, int]] = []
    for path in folder.rglob("*"):
        relative = path.relative_to(folder)
        if _skipped(relative) or not path.is_file():
            continue
        stat = path.stat()
        entries.append((relative.as_posix(), stat.st_mtime_ns, stat.st_size))
    return tuple(sorted(entries))


def _skipped(relative: Path) -> bool:
    """Whether *relative*, below an example folder, is hidden or in :data:`OUTPUTS_FOLDER`."""
    return any(part.startswith(".") for part in relative.parts) or _is_output(relative.as_posix())


def _is_output(inside: str) -> bool:
    """Whether the POSIX path *inside*, below an example folder, is :data:`OUTPUTS_FOLDER` or in it."""
    return inside.strip("/").split("/", 1)[0] == OUTPUTS_FOLDER


def _travels(volume: str, relative: str, haybale_name: str) -> bool:
    if volume == EXAMPLES_KEY:
        return relative.startswith(f"{haybale_name}/")
    owner = volume_owner(volume)
    return owner not in ("user", _BUILTIN_LIBRARY)


def _meta(values: Any, name: str) -> str:
    """The metadata value *name* as text; empty when the graph has none."""
    return str(values.get(name, "") or "") if isinstance(values, dict) else ""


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
    """Every non-empty ``{"volume", "relative"}`` value below *value*, skipping port declarations.

    An outlet's value is skipped too: a run left it there (List Files' ``files``), the graph
    does not set it.
    """
    if isinstance(value, dict):
        volume, relative = value.get("volume"), value.get("relative")
        if isinstance(volume, str) and isinstance(relative, str):
            if relative:
                yield volume, relative
            return
        if _is_outlet(value):
            return
        for name, child in value.items():
            # A port's ``kwargs`` is its declaration (the type's default), not a value the graph stores.
            if name != "kwargs":
                yield from _volume_paths(child)
    elif isinstance(value, list):
        for child in value:
            yield from _volume_paths(child)


def _is_outlet(value: dict[str, Any]) -> bool:
    """Whether *value* is a saved port whose declaration makes it an outlet."""
    kwargs = value.get("kwargs")
    return isinstance(kwargs, dict) and kwargs.get("port_type") == PortType.OUTLET.value


@dataclass(frozen=True)
class ExampleTarget:
    """A library of the open project that an example can be saved for.

    Attributes:
        library: The library's id.
        label: Its display name.
        haybale_name: Its name in ``haybale.toml``, which names its folder of the Examples volume.
        folder: Where it keeps its examples in the project (its ``examples_path``), which
            need not exist yet.
        package_root: The library's package folder, whose ``pyproject.toml`` names its
            dependencies.

    Example::

        target = example_targets(library_registry, project_root)[0]
        path = target.folder / "blur.haywire"
        problems = target.check(path)
    """

    library: str
    label: str
    haybale_name: str
    folder: Path
    package_root: Path

    def check(self, file: Path) -> list[str]:
        """Return why the example *file* in :attr:`folder` would not work where the library is installed.

        Raises:
            OSError: If the file cannot be read.
            ValueError: If it is not a graph file.
        """
        return check_example(file, self.folder, self.library, self.haybale_name, self.package_root)


def example_targets(library_registry: LibraryRegistry, project_root: Path) -> list[ExampleTarget]:
    """Return the libraries of the project at *project_root* (below its ``barn/``), by label.

    Only an editable library counts: its files on disk are the ones loaded.
    """
    barn = (project_root / "barn").resolve()
    targets: list[ExampleTarget] = []
    for library_id in library_registry.list_names():
        module_dir = _project_module_dir(library_registry, library_id, barn)
        if module_dir is None:
            continue
        identity = library_registry.get_library_identity(library_id)
        name = str(read_raw(module_dir).get("name") or identity.name or library_id)
        targets.append(
            ExampleTarget(
                library=library_id,
                label=identity.label or library_id,
                haybale_name=name,
                folder=library_examples_folder(project_root, module_dir, name),
                package_root=module_dir.parent,
            )
        )
    return sorted(targets, key=lambda target: target.label.lower())


def project_examples_folder(
    library_registry: LibraryRegistry, project_root: Path, haybale_name: str
) -> Path | None:
    """Return where the project library *haybale_name* keeps its examples, or ``None`` if there is none.

    The library's ``examples_path`` (see :func:`library_examples_folder`), whether or not the
    folder exists; a library counts as in :func:`example_targets`. The Examples volume
    resolves ``<haybale_name>/…`` there.
    """
    barn = (project_root / "barn").resolve()
    for library_id in library_registry.list_names():
        if library_registry.get_library_identity(library_id).name != haybale_name:
            continue
        module_dir = _project_module_dir(library_registry, library_id, barn)
        if module_dir is not None:
            return library_examples_folder(project_root, module_dir, haybale_name)
    return None


def _project_module_dir(library_registry: LibraryRegistry, library_id: str, barn: Path) -> Path | None:
    """The module folder of *library_id* when it is an editable library below *barn*, else ``None``."""
    install_type = library_registry.get_library_install_type(library_id)
    if install_type is None or not install_type.is_editable():
        return None
    identity = library_registry.get_library_identity(library_id)
    if not identity.folder_path:
        return None
    module_dir = Path(identity.folder_path)
    return module_dir if module_dir.resolve().is_relative_to(barn) else None
