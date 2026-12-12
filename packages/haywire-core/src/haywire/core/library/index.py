"""The library index: a library's nodes, their ports and its examples, as ``haywire docs`` writes them.

A node declares its ports only once it is built, and building every node in the studio is
unsafe (some grab hardware). ``haywire docs`` builds them in its own process and writes what
it finds to ``<module>/docs/index.json``, which ships with the library. :class:`LibraryIndex`
reads those files for the studio: node search filters by port with it, and Component Detail
lists the examples that use a node.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

from haywire.core.di.context import get_workspace_root
from haywire.core.library.examples import ExampleFile
from haywire.core.marketstall.host_providers import resolve_host
from haywire.core.volumes import EXAMPLES_KEY, VolumeError, volume_location

logger = logging.getLogger(__name__)

__all__ = [
    "INDEX_FILE",
    "INDEX_SCHEMA",
    "IndexExample",
    "IndexFile",
    "IndexPort",
    "IndexSource",
    "LibraryIndex",
]

INDEX_FILE = "docs/index.json"
"""Where a library's index lies, relative to its module folder."""

INDEX_SCHEMA = 1
"""The format version ``haywire docs`` writes; a file with another one is not read."""


@dataclass(frozen=True)
class IndexPort:
    """One port of a node, as built with its defaults.

    Attributes:
        direction: ``"inlet"``, ``"outlet"``, ``"swinglet"`` (both) or ``"config"``.
        wire: The port's wire key: its wire type's id, ``"*"`` for a bare ``ADD`` slot,
            ``None`` for a port without a wire type.
        type: The port's type written out, outermost first, as registry keys:
            ``(POOLED, ARRAY, STRING)`` for a ``POOLED[ARRAY[STRING]]`` port.
        data_type: The type a value travels on an edge as, written out the same way:
            ``(ARRAY, STRING)`` for that port, ``(INT,)`` for an ``OPTIONAL[INT]`` one.
            Auto-wiring compares this one.
    """

    id: str
    direction: str
    wire: str | None
    type: tuple[str, ...] = ()
    data_type: tuple[str, ...] = ()
    hidden: bool = False


@dataclass(frozen=True)
class IndexSource:
    """Where the library was published from, to fetch its examples.

    Attributes:
        origin: The repository's URL, from ``haybale.toml``; empty when it declares none.
        ref: The release tag, ``v<version>``.
        path: The package's folder in the repository, POSIX; empty for a library without a
            package of its own.
        examples: The library's example folder in the repository, POSIX with a trailing
            ``/``; empty without examples.
    """

    origin: str = ""
    ref: str = ""
    path: str = ""
    examples: str = ""


@dataclass(frozen=True)
class IndexExample:
    """One example graph of a library.

    Attributes:
        library: The id of the library whose example folder holds the graph.
        path: The graph's path below that folder, POSIX.
        uses: Every registry key the graph places, with the ids of its wired ports.
        source: Where that library was published from.
    """

    library: str
    path: str
    label: str
    description: str
    uses: dict[str, list[str]] = field(default_factory=dict)
    source: IndexSource = field(default_factory=IndexSource)

    def local_file(self) -> Path | None:
        """Return the example's file on this machine, or ``None`` when it is not here.

        It is looked for in the library's folder of the Examples volume
        (``<examples>/<haybale-name>/``), where a download puts it, then at its project path
        in the open project, where the library's author keeps it.
        """
        folder = PurePosixPath(self.source.examples).name or self.library
        candidates: list[Path] = []
        try:
            candidates.append(volume_location(EXAMPLES_KEY) / folder / self.path)
        except VolumeError:
            pass  # No project is open: there is no Examples volume to look in.
        try:
            if self.source.examples:
                candidates.append(get_workspace_root() / self.source.examples / self.path)
        except RuntimeError:
            pass  # No project is open.
        return next((file for file in candidates if file.is_file()), None)

    def url(self) -> str | None:
        """Return the example's page in the library's repository at its release, or ``None``.

        ``None`` when the index names no origin, tag or example folder, or the host is unknown.
        """
        source = self.source
        if not (source.origin and source.ref and source.examples):
            return None
        provider = resolve_host(urlparse(source.origin).hostname or "")
        parsed = provider.parse_origin(source.origin) if provider is not None else None
        if provider is None or parsed is None:
            return None
        owner, repo = parsed
        return provider.blob_url(owner, repo, source.ref, f"{source.examples.rstrip('/')}/{self.path}")


@dataclass(frozen=True)
class IndexFile:
    """One library's index, as read from its ``docs/index.json``.

    Attributes:
        nodes: Registry key → the node's ports, or ``None`` when ``haywire docs`` could not
            build the node. Macros are listed like nodes.
        files: Every file of the library's example folder, for a download.
    """

    library: str
    version: str
    source: IndexSource
    nodes: dict[str, list[IndexPort] | None]
    examples: dict[str, IndexExample]
    files: list[ExampleFile]

    @classmethod
    def from_json(cls, data: Any) -> IndexFile:
        """Build an index from its parsed JSON.

        Raises:
            ValueError: If *data* is not an index of schema ``INDEX_SCHEMA``.
        """
        if not isinstance(data, dict) or data.get("schema") != INDEX_SCHEMA:
            raise ValueError(f"not a library index of schema {INDEX_SCHEMA}")
        library = str(data.get("library", ""))
        raw_source = data.get("source")
        source: dict[str, Any] = raw_source if isinstance(raw_source, dict) else {}
        fields = ("origin", "ref", "path", "examples")
        index_source = IndexSource(**{name: str(source.get(name, "")) for name in fields})
        nodes: dict[str, list[IndexPort] | None] = {}
        for key, node in _items(data.get("nodes")):
            ports = node.get("ports") if isinstance(node, dict) else None
            nodes[key] = (
                None if not isinstance(ports, list) else [_port(p) for p in ports if isinstance(p, dict)]
            )
        examples = {
            path: IndexExample(
                library=library,
                path=path,
                label=str(example.get("label", "")),
                description=str(example.get("description", "")),
                uses={
                    str(k): [str(p) for p in v]
                    for k, v in _items(example.get("uses"))
                    if isinstance(v, list)
                },
                source=index_source,
            )
            for path, example in _items(data.get("examples"))
            if isinstance(example, dict)
        }
        files = [
            ExampleFile(str(entry["path"]), int(entry["size"]))
            for entry in data.get("files", [])
            if isinstance(entry, dict)
            and isinstance(entry.get("path"), str)
            and isinstance(entry.get("size"), int)
        ]
        return cls(
            library=library,
            version=str(data.get("version", "")),
            source=index_source,
            nodes=nodes,
            examples=examples,
            files=files,
        )


class LibraryIndex:
    """The indexes of the loaded libraries, each read on first use and kept until forgotten.

    A library without an index, or with one that cannot be read, has none (logged once);
    its nodes then count as unknown, never as portless.

    Example::

        index = LibraryIndex()
        ports = index.ports("haybale-image:node:Blur", "/path/to/haybale_image")
        index.forget("/path/to/haybale_image")  # after the library reloads
    """

    def __init__(self) -> None:
        """Start with nothing read."""
        self._files: dict[str, IndexFile | None] = {}

    def file(self, folder: str | Path) -> IndexFile | None:
        """Return the index of the library in module *folder*, or ``None`` when it has none."""
        folder_key = str(folder)
        if folder_key not in self._files:
            self._files[folder_key] = _read(Path(folder_key) / INDEX_FILE)
        return self._files[folder_key]

    def ports(self, registry_key: str, folder: str | Path) -> list[IndexPort] | None:
        """Return the ports of the node *registry_key* from the library in *folder*.

        Returns ``None`` when the index does not know the node's ports: no index, the key
        not in it, or the node could not be built.
        """
        index = self.file(folder)
        return index.nodes.get(registry_key) if index is not None else None

    def forget(self, folder: str | Path) -> None:
        """Drop what was read for the library in *folder*; the next use reads its file again."""
        self._files.pop(str(folder), None)


def _read(path: Path) -> IndexFile | None:
    if not path.is_file():
        return None
    try:
        return IndexFile.from_json(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError) as exc:
        logger.warning("Ignoring the library index %s: %s", path, exc)
        return None


def _items(value: Any) -> list[tuple[str, Any]]:
    return [(str(k), v) for k, v in value.items()] if isinstance(value, dict) else []


def _port(raw: dict[str, Any]) -> IndexPort:
    wire = raw.get("wire")
    return IndexPort(
        id=str(raw.get("id", "")),
        direction=str(raw.get("direction", "")),
        wire=wire if isinstance(wire, str) else None,
        type=_chain(raw.get("type")),
        data_type=_chain(raw.get("data_type")),
        hidden=bool(raw.get("hidden", False)),
    )


def _chain(value: Any) -> tuple[str, ...]:
    return tuple(str(key) for key in value) if isinstance(value, list) else ()
