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
    identity = node_info.identity
    return text_tier(query, identity.label, identity.search_tags, identity.description)


def text_tier(
    query: str, label: str, search_tags: list[str] | tuple[str, ...] = (), description: str = ""
) -> int | None:
    """How well *query* finds a node with this *label*, *search_tags* and *description*.

    The rule of :func:`search_tier`, for a node known only by these texts: a node of a
    library that is not installed, read from its library index.
    """
    words = query.lower().split()
    if not words:
        return 0
    label = label.lower()
    tags = [tag.lower() for tag in search_tags]
    description = description.lower()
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


#: A query token's prefix → the direction of the dragged pin a matching port would take.
_PORT_TOKENS = {"in": ("outlet",), "out": ("inlet",), "type": ("outlet", "inlet")}


@dataclass(frozen=True)
class PortFilter:
    """A ``in:T``, ``out:T`` or ``type:T`` token: the node needs a port of type ``T`` facing that way.

    Attributes:
        dragged: The directions of a dragged pin the port must take a wire from: ``("outlet",)``
            for an inlet (``in:``), ``("inlet",)`` for an outlet (``out:``), both for ``type:``.
        type_name: The type as typed: a registry id (``IMAGE``) or key (``lib:type:IMAGE``),
            with its elements in brackets (``ARRAY[STRING]``) or without.
    """

    dragged: tuple[str, ...]
    type_name: str

    @property
    def chain(self) -> tuple[str, ...]:
        """The type's names, outermost first.

        ``POOLED[ARRAY[STRING]]`` gives ``("POOLED", "ARRAY", "STRING")``.
        """
        return tuple(name for name in re.split(r"[\[\]]", self.type_name) if name)


@dataclass(frozen=True)
class NodeQuery:
    """A node search query split into its words and its tokens.

    ``in:T``, ``out:T`` and ``type:T`` keep the nodes with a port of type ``T`` that is an
    inlet, an outlet or either (``port_fits``, loosely: ``in:STRING`` keeps an
    ``ARRAY[STRING]`` inlet too); ``lib:x`` keeps the nodes of the libraries ``x`` names
    (see ``library_named``). Tokens filter, words rank (``search_tier``). A token's prefix
    is case-insensitive; one with nothing after the colon is ignored.

    Example::

        query = NodeQuery.parse("in:IMAGE blur lib:image")
        query.words  # "blur"
        query.ports  # [PortFilter(("outlet",), "IMAGE")]
        query.libraries  # ["image"]
    """

    words: str
    ports: tuple[PortFilter, ...] = ()
    libraries: tuple[str, ...] = ()

    @property
    def has_tokens(self) -> bool:
        """Whether the query filters by port or library."""
        return bool(self.ports or self.libraries)

    @classmethod
    def parse(cls, query: str) -> NodeQuery:
        """Split *query* into its words and its tokens."""
        words: list[str] = []
        ports: list[PortFilter] = []
        libraries: list[str] = []
        for part in query.split():
            prefix, colon, value = part.partition(":")
            prefix = prefix.lower()
            if colon and prefix in _PORT_TOKENS:
                if value:
                    ports.append(PortFilter(_PORT_TOKENS[prefix], value))
            elif colon and prefix == "lib":
                if value:
                    libraries.append(value.lower())
            else:
                words.append(part)
        return cls(" ".join(words), tuple(ports), tuple(libraries))

    def library_named(self, library: LibraryIdentity | None, registry_key: str) -> bool:
        """Return whether every ``lib:`` token names the node's library.

        ``x`` names a library whose id, id after its first ``-`` (``audio`` for
        ``haybale-audio``) or label starts with it, ignoring case.
        """
        library_id = registry_key.split(":", 1)[0].lower()
        names = [library_id, library_id.partition("-")[2]]
        if library is not None and library.label:
            names.append(library.label.lower())
        return all(any(name.startswith(wanted) for name in names if name) for wanted in self.libraries)
