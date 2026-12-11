from __future__ import annotations

from dataclasses import dataclass

from haywire.core.library.identity import LibraryIdentity

from .identity import NodeIdentity


@dataclass(frozen=True)
class NodeInfo:
    """Composed node metadata used by NodeFactory discovery APIs."""

    identity: NodeIdentity
    library: LibraryIdentity | None
    is_macro: bool = False
    """Whether this entry is a macro document rather than a node class.

    Decided where the info is built, so a consumer needs neither the registry
    nor ``is_macro_key`` to tell the two apart. Unrelated to
    ``NodeIdentity._is_macro_node``, which marks the single class that stands
    for a placement.
    """


def matches_query(node_info: NodeInfo, query: str) -> bool:
    """Whether every word of *query* occurs in the node's label, description or a search tag.

    The match is case-insensitive and ignores the order of the words, and each word may
    occur in a different field: ``"image event"`` matches what ``"event image"`` does.
    A query with no words matches every node.
    """
    searchable = [
        node_info.identity.label.lower(),
        node_info.identity.description.lower(),
        *[tag.lower() for tag in node_info.identity.search_tags],
    ]
    return all(any(word in text for text in searchable) for word in query.lower().split())
