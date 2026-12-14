"""Write a library's index (``docs/index.json``) from its extracted docs and its example folder.

The format is read by ``haywire.core.library.index``; see ``docs/reference/files/library-index.md``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from haywire.core.library.examples import (
    ExampleFile,
    ExampleGraph,
    allowed_libraries,
    example_problems,
    examples_folder,
    scan_examples,
)
from haywire.core.library.haybale_toml import read_raw
from haywire.core.library.index import INDEX_SCHEMA, IndexSource
from haywire_studio.packaging.docs.model import LibraryDoc

#: The kinds an index lists as nodes: both are placed on a canvas and have ports.
_NODE_KINDS = ("node", "macro")


@dataclass(frozen=True)
class LibraryExamples:
    """A library's example folder as read for its index.

    Attributes:
        graphs: The example graphs, sorted by path.
        files: Every file of the folder with its size.
        problems: One coverage line per example that cannot be read or would not work
            where the library is installed.
    """

    graphs: list[ExampleGraph]
    files: list[ExampleFile]
    problems: list[str]


def project_root(module_dir: Path) -> Path | None:
    """Return the nearest folder at or above *module_dir* that holds ``.git``, or ``None``."""
    for folder in (module_dir.resolve(), *module_dir.resolve().parents):
        if (folder / ".git").exists():
            return folder
    return None


def read_library_examples(
    module_dir: Path, package_root: Path | None, library_id: str, root: Path | None
) -> tuple[LibraryExamples, str]:
    """Read the library's example folder below the project *root*.

    Returns:
        The examples (none when the library has no folder) and the folder's path relative
        to *root*, POSIX with a trailing ``/`` (empty without a folder).
    """
    name = str(read_raw(module_dir).get("name") or library_id)
    folder = examples_folder(root, module_dir, name) if root is not None else None
    if folder is None or root is None:
        return LibraryExamples([], [], []), ""
    graphs, files, problems = scan_examples(folder)
    allowed = allowed_libraries(library_id, package_root)
    for graph in graphs:
        problems.extend(example_problems(graph, name, allowed, folder))
    return LibraryExamples(graphs, files, problems), f"{folder.relative_to(root).as_posix()}/"


def index_source(
    module_dir: Path, package_root: Path | None, version: str, root: Path | None, examples: str
) -> IndexSource:
    """Return where the library is published from: its ``haybale.toml`` ``origin``, tag ``v<version>``."""
    origin = read_raw(module_dir).get("origin")
    path = ""
    if package_root is not None and root is not None and package_root.resolve().is_relative_to(root):
        path = package_root.resolve().relative_to(root).as_posix()
    return IndexSource(
        origin=origin if isinstance(origin, str) else "",
        ref=f"v{version}" if version else "",
        path=path,
        examples=examples,
    )


def build_index(doc: LibraryDoc, source: IndexSource, examples: LibraryExamples) -> dict[str, Any]:
    """Return the index of *doc*'s library as a JSON-ready dict."""
    using: dict[str, list[str]] = {}
    for graph in examples.graphs:
        for key in graph.uses:
            using.setdefault(key, []).append(graph.path)
    nodes: dict[str, Any] = {}
    for record in doc.components:
        if record.kind not in _NODE_KINDS:
            continue
        entry: dict[str, Any] = {}
        if not record.build_error:
            entry["ports"] = [
                {
                    "id": port.id,
                    "direction": port.direction,
                    "wire": port.wire_type,
                    "type": list(port.type_chain),
                    "data_type": list(port.stored_chain),
                    "hidden": port.hidden,
                }
                for port in record.ports
            ]
        if record.registry_key in using:
            entry["examples"] = sorted(using[record.registry_key])
        nodes[record.registry_key] = entry
    pairs = {
        (record.extra.get("converts_from"), record.extra.get("converts_to"))
        for record in doc.components
        if record.kind == "adapter"
    }
    adapters = sorted((source, target) for source, target in pairs if source and target)
    parents = {
        record.registry_key: list(record.extra["parents"])
        for record in doc.components
        if record.kind == "type" and record.extra.get("parents")
    }
    return {
        "schema": INDEX_SCHEMA,
        "library": doc.library_id,
        "version": doc.version,
        "source": {
            "origin": source.origin,
            "ref": source.ref,
            "path": source.path,
            "examples": source.examples,
        },
        "nodes": nodes,
        "adapters": [list(pair) for pair in adapters],
        "parents": parents,
        "examples": {
            graph.path: {
                "label": graph.label,
                "description": graph.description,
                "uses": graph.uses,
                "libraries": graph.libraries,
            }
            for graph in examples.graphs
        },
        "files": [{"path": file.path, "size": file.size} for file in examples.files],
    }


def render_index(index: dict[str, Any]) -> str:
    """Return *index* as the text of ``docs/index.json``, keys sorted so the output is deterministic."""
    return json.dumps(index, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
