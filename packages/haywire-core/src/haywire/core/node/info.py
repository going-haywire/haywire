from __future__ import annotations

import re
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


def search_tier(node_info: NodeInfo, query: str) -> int | None:
    """How well *query* finds the node: ``0`` best to ``3``, or ``None`` when it does not.

    Every word of *query* must start a word in the node's label, description or a search
    tag, case-insensitively and in any order: ``"tick"`` finds "Tick Event" and "one block
    per clock tick", not "sticks"; ``"imag even"`` finds "Image Event". Each word may hit a
    different field. The tier says where the words hit:

    - ``0``: the label starts with the query's words, in order ("tick e" for "Tick Event");
    - ``1``: every word is in the label;
    - ``2``: every word is in the label or a search tag;
    - ``3``: some word is only in the description.

    A query with no words finds every node, at tier ``0``.
    """
    words = query.lower().split()
    if not words:
        return 0
    label = node_info.identity.label.lower()
    tags = [tag.lower() for tag in node_info.identity.search_tags]
    description = node_info.identity.description.lower()
    if not all(_starts_a_word(word, [label, description, *tags]) for word in words):
        return None
    if label.startswith(" ".join(words)):
        return 0
    if all(_starts_a_word(word, [label]) for word in words):
        return 1
    if all(_starts_a_word(word, [label, *tags]) for word in words):
        return 2
    return 3


def _starts_a_word(word: str, texts: list[str]) -> bool:
    """Whether *word* occurs in one of *texts* where no letter or digit precedes it."""
    pattern = re.compile(r"(?<![^\W_])" + re.escape(word))
    return any(pattern.search(text) for text in texts)
