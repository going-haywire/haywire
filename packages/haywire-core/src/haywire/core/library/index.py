"""The library index: a library's nodes, ports, conversions and examples, as ``haywire docs`` writes them.

A node declares its ports only once it is built, and building every node in the studio is
unsafe (some grab hardware). ``haywire docs`` builds them in its own process and writes what
it finds to ``<module>/docs/index.json``, which ships with the library. :class:`LibraryIndex`
reads those files for the studio: node search filters by port with it, following the
adapters and the types' parents (:class:`Conversions`), and Component Detail lists the examples
that use a node.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from haywire.core.library.examples import ExampleFile
from haywire.core.types.wire import type_named

logger = logging.getLogger(__name__)

__all__ = [
    "ADAPTER_HOPS",
    "INDEX_FILE",
    "INDEX_SCHEMA",
    "Conversions",
    "IndexExample",
    "IndexFile",
    "IndexPort",
    "IndexSource",
    "LibraryIndex",
    "read_index",
]

INDEX_FILE = "docs/index.json"
"""Where a library's index lies, relative to its module folder."""

INDEX_SCHEMA = 1
"""The format version ``haywire docs`` writes; a file with another one is not read."""

ADAPTER_HOPS = 3
"""The most adapters a conversion chains, as ``AdapterRegistry.find_adapter_chain``."""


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


@dataclass(frozen=True)
class IndexFile:
    """One library's index, as read from its ``docs/index.json``.

    Attributes:
        nodes: Registry key → the node's ports, or ``None`` when ``haywire docs`` could not
            build the node. Macros are listed like nodes.
        files: Every file of the library's example folder, for a download.
        adapters: Each adapter of the library as the registry keys of the types it converts
            from and to, sorted.
        parents: Each type of the library that derives from registered types, with their
            registry keys, nearest first.
    """

    library: str
    version: str
    source: IndexSource
    nodes: dict[str, list[IndexPort] | None]
    examples: dict[str, IndexExample]
    files: list[ExampleFile]
    adapters: tuple[tuple[str, str], ...] = ()
    parents: dict[str, tuple[str, ...]] = field(default_factory=dict)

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
        adapters = tuple(
            (str(pair[0]), str(pair[1]))
            for pair in data.get("adapters", [])
            if isinstance(pair, list) and len(pair) == 2
        )
        parents = {key: _chain(value) for key, value in _items(data.get("parents"))}
        return cls(
            library=library,
            version=str(data.get("version", "")),
            source=index_source,
            nodes=nodes,
            examples=examples,
            files=files,
            adapters=adapters,
            parents=parents,
        )


class Conversions:
    """Which types an edge converts into which, read from the libraries' indexes.

    A value of one type converts into another where an edge would build the conversion
    (``AdapterFactory.create_chain``):

    - into a type it derives from (*parents*), with no adapter;
    - through a chain of at most ``ADAPTER_HOPS`` adapters (*pairs*), from the type itself or
      from a type it derives from;
    - inside a container, one level deep: the items convert as above, the container is the
      same at both ends, and an adapter converts that container into itself, which the
      edge gives the items' chain.

    A type is a chain of names, outermost first, each a registry key or its id in any case,
    as ``port_fits`` takes them. The rules read only the pairs and parents, never a type
    by name. What a type reaches is worked out once.

    Example::

        conversions = Conversions([("lib:type:INT", "lib:type:FLOAT")])
        conversions.converts(("INT",), ("lib:type:FLOAT",))  # True
        conversions.converts(("FLOAT",), ("INT",))  # False: no adapter back
    """

    def __init__(
        self, pairs: Iterable[tuple[str, str]], parents: Mapping[str, Sequence[str]] | None = None
    ) -> None:
        """Hold the adapter *pairs* (source key, target key) and each type's *parents* (keys)."""
        self._pairs = tuple(dict.fromkeys(pairs))
        self._targets: dict[str, set[str]] = {}
        for source, target in self._pairs:
            self._targets.setdefault(source, set()).add(target)
        self._parents = {key: tuple(keys) for key, keys in (parents or {}).items()}
        self._keys = set(self._targets) | set(self._parents)
        self._reached: dict[str, frozenset[str]] = {}
        self._answers: dict[tuple[tuple[str, ...], tuple[str, ...]], bool] = {}

    @property
    def pairs(self) -> tuple[tuple[str, str], ...]:
        """The adapter pairs (source key, target key) these conversions follow."""
        return self._pairs

    @property
    def parents(self) -> dict[str, tuple[str, ...]]:
        """Each type's registered parents (keys), nearest first."""
        return dict(self._parents)

    def converts(self, source: Sequence[str], target: Sequence[str]) -> bool:
        """Whether an edge converts a value of type *source* into type *target*, each a chain."""
        question = (tuple(source), tuple(target))
        answer = self._answers.get(question)
        if answer is None:
            answer = self._chain_converts(*question)
            self._answers[question] = answer
        return answer

    def _chain_converts(self, source: tuple[str, ...], target: tuple[str, ...]) -> bool:
        if len(source) != len(target) or not 1 <= len(source) <= 2:
            return False
        if len(source) == 2:
            outer, other = source[0], target[0]
            if not (type_named(outer, other) or type_named(other, outer)):
                return False
            if not self._adapts_directly(outer, other):
                return False
        return any(type_named(target[-1], key) for key in self._reach(source[-1]))

    def _adapts_directly(self, source: str, target: str) -> bool:
        """Whether one adapter converts *source* into *target*."""
        return any(
            type_named(target, reached)
            for key, targets in self._targets.items()
            if type_named(source, key)
            for reached in targets
        )

    def _reach(self, source: str) -> frozenset[str]:
        """The keys *source* converts into: its parents, and what adapters reach from it or them."""
        cached = self._reached.get(source.lower())
        if cached is not None:
            return cached
        starts = {key for key in self._keys if type_named(source, key)}
        origins = starts | {parent for key in starts for parent in self._parents.get(key, ())}
        reached = set(origins)
        for origin in origins:
            reached |= self._hops(origin)
        result = frozenset(reached - starts)
        self._reached[source.lower()] = result
        return result

    def _hops(self, origin: str) -> set[str]:
        """The keys adapters lead to from *origin*, breadth first up to ``ADAPTER_HOPS``."""
        frontier = {origin}
        seen = {origin}
        for _ in range(ADAPTER_HOPS):
            frontier = {
                target for key in frontier for target in self._targets.get(key, ()) if target not in seen
            }
            seen |= frontier
        return seen - {origin}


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
        self._conversions: tuple[frozenset[str], Conversions] | None = None

    def file(self, folder: str | Path) -> IndexFile | None:
        """Return the index of the library in module *folder*, or ``None`` when it has none."""
        folder_key = str(folder)
        if folder_key not in self._files:
            self._files[folder_key] = read_index(folder_key)
        return self._files[folder_key]

    def ports(self, registry_key: str, folder: str | Path) -> list[IndexPort] | None:
        """Return the ports of the node *registry_key* from the library in *folder*.

        Returns ``None`` when the index does not know the node's ports: no index, the key
        not in it, or the node could not be built.
        """
        index = self.file(folder)
        return index.nodes.get(registry_key) if index is not None else None

    def conversions(self, folders: Iterable[str | Path]) -> Conversions:
        """Return the conversions the adapters and types of the libraries in *folders* make, together.

        A library without an index adds none. Kept until the folders change or one is forgotten.
        """
        wanted = frozenset(str(folder) for folder in folders)
        if self._conversions is None or self._conversions[0] != wanted:
            files = [index for folder in sorted(wanted) if (index := self.file(folder)) is not None]
            pairs = [pair for index in files for pair in index.adapters]
            parents = {key: keys for index in files for key, keys in index.parents.items()}
            self._conversions = (wanted, Conversions(pairs, parents))
        return self._conversions[1]

    def forget(self, folder: str | Path) -> None:
        """Drop what was read for the library in *folder*; the next use reads its file again."""
        self._files.pop(str(folder), None)
        self._conversions = None


def read_index(folder: str | Path) -> IndexFile | None:
    """Return the index of the library in module *folder*, or ``None`` when it has none.

    A file that cannot be read or is not an index counts as none (logged).
    """
    path = Path(folder) / INDEX_FILE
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
