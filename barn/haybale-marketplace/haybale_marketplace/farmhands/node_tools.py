"""haybale-marketplace_find_nodes: find nodes across installed and available libraries."""

from __future__ import annotations

import asyncio
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from haybale_marketplace.farmhands.catalog_tools import _marketplace_state
from haywire.api.workbench import (
    AccessTier,
    Farmhand,
    FarmhandContext,
    ToolAnnotations,
    farmhand,
    truncation_note,
)
from haywire.core.library.index import Conversions, IndexFile, IndexPort, read_index
from haywire.core.library.registry import LibraryRegistry
from haywire.core.marketstall.row_index import example_url, fetch_row_index
from haywire.core.node.factory import NodeFactory, ports_fit
from haywire.core.node.info import NodeQuery, text_tier


@dataclass(frozen=True)
class _Found:
    """One node the query finds, with what ranks it."""

    fit: int
    tier: int
    registry_key: str
    label: str
    library: str
    installed: bool
    ports: list[IndexPort] | None
    index: IndexFile | None

    @property
    def rank(self) -> tuple[Any, ...]:
        """Exact port fits first, then how well the words find it, installed before available."""
        return (self.fit, self.tier, not self.installed, self.label.lower(), self.registry_key)


def _short(key: str) -> str:
    """A registry key's last part: ``IMAGE`` for ``haybale-image:type:IMAGE``."""
    return key.rsplit(":", 1)[-1]


def _type_name(chain: tuple[str, ...]) -> str:
    """A type chain written as node search's tokens take it: ``POOLED[ARRAY[STRING]]``."""
    names = [_short(key) for key in chain]
    if not names:
        return ""
    return "".join(f"{name}[" for name in names[:-1]) + names[-1] + "]" * (len(names) - 1)


def _label_of(registry_key: str) -> str:
    """The label of a node known only by its key: ``Image Event Node`` for ``…:ImageEventNode``."""
    return re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", _short(registry_key))


def _row(found: _Found) -> dict:
    ports = (
        None
        if found.ports is None
        else [
            {"id": port.id, "direction": port.direction, "type": _type_name(port.type)}
            for port in found.ports
            if not port.hidden
        ]
    )
    examples = []
    if found.index is not None:
        for example in sorted(found.index.examples.values(), key=lambda e: e.path):
            if found.registry_key not in example.uses:
                continue
            entry = {"path": example.path, "label": example.label or example.path}
            url = example_url(found.index, example.path)
            if url:
                entry["url"] = url
            examples.append(entry)
    return {
        "registry_key": found.registry_key,
        "label": found.label,
        "library": found.library,
        "installed": found.installed,
        "ports": ports,
        "examples": examples,
    }


@farmhand(
    label="Find nodes",
    description="Find nodes in installed and available libraries by words, ports and library.",
    instructions="Find nodes across installed libraries and the marketplace's available ones, with "
    "node search's query grammar: words, plus tokens in:T (an inlet of type T), out:T (an outlet), "
    "type:T (either) and lib:x (libraries whose id, id after its first '-' or label starts with x). "
    "T is a type id as written in the ports (IMAGE, ARRAY[STRING]). Example: 'in:IMAGE out:MASK face'. "
    "Each node comes with its library, whether that library is installed, its ports (null when "
    "unknown) and the example graphs of its library that place it. An available library is read "
    "from its library index at the catalog row's release (network, cached); a node there is "
    "known by its key only, so words match the key's name. Narrow with lib: to fetch fewer "
    "indexes. Results are paged (limit/offset).",
    registry_id="find_nodes",
    annotations=ToolAnnotations(read_only_hint=True, open_world_hint=True),
    requires=AccessTier.VIEW,
)
class MarketplaceFindNodesTool(Farmhand):
    async def run(self, ctx: FarmhandContext, query: str, limit: int = 25, offset: int = 0) -> dict:
        parsed = NodeQuery.parse(query)
        registry = ctx.registry(LibraryRegistry)
        installed_ids = set(registry.list_names())

        factory = ctx.registry(NodeFactory)
        found = _installed_nodes(factory, query, parsed)

        rows = [
            row
            for row in _marketplace_state(ctx).get_project_haybales()
            if row.name not in installed_ids and _library_wanted(parsed, row.name, row.label)
        ]
        indexes = await asyncio.gather(*(asyncio.to_thread(fetch_row_index, row) for row in rows))
        unreachable = sorted(row.name for row, index in zip(rows, indexes, strict=True) if index is None)
        for row, index in zip(rows, indexes, strict=True):
            if index is not None:
                found.extend(_available_nodes(index, row.name, parsed, factory.conversions()))

        found.sort(key=lambda entry: entry.rank)
        total = len(found)
        page = [_row(entry) for entry in found[offset : offset + limit]]
        summary = (
            f"{total} nodes found ({sum(1 for f in found if f.installed)} installed, "
            f"{sum(1 for f in found if not f.installed)} available)."
            f"{truncation_note(len(page), total, offset)}"
        )
        result: dict[str, Any] = {"summary": summary, "nodes": page, "total": total}
        if unreachable:
            result["unreachable"] = unreachable
            result["help"] = (
                "The libraries under 'unreachable' have no library index this studio could fetch "
                "(no origin or release in their row, offline with nothing cached, or none published); "
                "their nodes are not searched."
            )
        elif page and any(not entry["installed"] for entry in page):
            result["help"] = (
                "Run haybale-marketplace_dry_run_install install_spec=<install_spec> to preview "
                "installing an available library (haybale-marketplace_list_available lists them)."
            )
        return result


def _library_wanted(parsed: NodeQuery, library_id: str, label: str = "") -> bool:
    """Whether every ``lib:`` token names the library (see ``NodeQuery.library_named``)."""
    names = [library_id.lower(), library_id.lower().partition("-")[2], label.lower()]
    return all(any(name.startswith(wanted) for name in names if name) for wanted in parsed.libraries)


def _installed_nodes(factory: NodeFactory, query: str, parsed: NodeQuery) -> list[_Found]:
    """The loaded nodes *query* finds, as node search finds them (``NodeFactory.search_nodes``)."""
    indexes: dict[str, IndexFile | None] = {}
    found: list[_Found] = []
    for node_info in factory.search_nodes(query):
        identity = node_info.identity
        key = identity.registry_key
        ports = factory.index_ports(key)
        # search_nodes kept only nodes whose ports answer the port tokens.
        adapts = factory.conversions().converts
        fit = (ports_fit(ports, parsed.ports, adapts) if ports is not None else None) if parsed.ports else 0
        folder = node_info.library.folder_path if node_info.library is not None else ""
        if folder and folder not in indexes:
            indexes[folder] = read_index(Path(folder))
        tier = text_tier(parsed.words, identity.label, identity.search_tags, identity.description)
        found.append(
            _Found(
                fit=fit or 0,
                tier=tier or 0,
                registry_key=key,
                label=identity.label,
                library=key.split(":", 1)[0],
                installed=True,
                ports=ports,
                index=indexes.get(folder) if folder else None,
            )
        )
    return found


def _available_nodes(
    index: IndexFile, library: str, parsed: NodeQuery, conversions: Conversions
) -> list[_Found]:
    """The nodes of an available library's index the query finds; words match the key's name.

    A port fits through the loaded libraries' *conversions* and the library's own adapters and
    types, as it would once the library is installed.
    """
    adapts = Conversions(
        [*conversions.pairs, *index.adapters], {**conversions.parents, **index.parents}
    ).converts
    found: list[_Found] = []
    for key, ports in index.nodes.items():
        fit = 0
        if parsed.ports:
            fit_or_none = None if ports is None else ports_fit(ports, parsed.ports, adapts)
            if fit_or_none is None:
                continue
            fit = fit_or_none
        label = _label_of(key)
        tier = text_tier(parsed.words, label)
        if tier is None:
            continue
        found.append(
            _Found(
                fit=fit,
                tier=tier,
                registry_key=key,
                label=label,
                library=library,
                installed=False,
                ports=ports,
                index=index,
            )
        )
    return found
