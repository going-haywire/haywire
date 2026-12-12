"""Node search: which nodes a typed query finds, and how well (#488).

``search_tier`` decides it for the canvas node search, ``NodeFactory.search_nodes`` and the
New Node wizard alike.
"""

from __future__ import annotations

import pytest

from haywire.core.node.identity import NodeIdentity
from haywire.core.node.info import NodeInfo, search_tier


def _info(label: str, description: str = "", tags: tuple[str, ...] = ()) -> NodeInfo:
    identity = NodeIdentity(
        registry_id=label,
        registry_key=f"t:node:{label}",
        label=label,
        description=description,
        search_tags=list(tags),
    )
    return NodeInfo(identity=identity, library=None)


IMAGE_EVENT = _info("Image Event", description="Fires when a frame arrives")


@pytest.mark.parametrize("query", ["image event", "event image", "EVENT Image", "  event   image  "])
def test_the_order_and_case_of_the_words_do_not_matter(query):
    assert search_tier(IMAGE_EVENT, query) is not None


def test_every_word_must_occur():
    assert search_tier(IMAGE_EVENT, "image audio") is None


def test_each_word_may_occur_in_a_different_field():
    """The word frame is only in the description, camera only in a tag."""
    node = _info("Image Event", description="Fires when a frame arrives", tags=("camera",))

    assert search_tier(node, "camera frame") is not None


def test_a_word_matches_the_start_of_a_word():
    assert search_tier(IMAGE_EVENT, "imag even") is not None


@pytest.mark.parametrize(
    ("description", "found"),
    [
        ("Sticks as a vector", False),  # inside a word: live check, "tick" found Gamepad Event
        ("one block per clock tick", True),
        ("the tick_rate setting", True),  # an underscore ends a word
        ("(tick) or not", True),
    ],
)
def test_a_word_inside_another_word_does_not_match(description, found):
    assert (search_tier(_info("Pad", description=description), "tick") is not None) is found


@pytest.mark.parametrize("query", ["", "   "])
def test_a_query_without_words_finds_every_node(query):
    assert search_tier(IMAGE_EVENT, query) is not None


@pytest.mark.parametrize(
    ("node", "query", "tier"),
    [
        (_info("Tick Event"), "tick e", 0),  # the label starts with the query
        (_info("Event Tick"), "tick", 1),  # in the label, not at its start
        (_info("Tick Event"), "event tick", 1),  # in the label, out of order
        (_info("Audio Clock", tags=("tick",)), "tick", 2),
        (_info("Audio Clock", tags=("tick",)), "clock tick", 2),  # label and tag
        (_info("Audio Mixer", description="one block per clock tick"), "tick", 3),
        (_info("Audio Mixer", description="one block per clock tick"), "mixer tick", 3),
    ],
)
def test_the_tier_says_where_the_words_hit(node, query, tier):
    assert search_tier(node, query) == tier


@pytest.mark.integration
def test_the_factory_lists_the_best_tier_first_then_by_label(library_system):
    """The live check's query: the Tick nodes came after Audio Clock and Audio Mixer."""
    from haywire.core.macro.registry import MacroRegistry
    from haywire.core.node.factory import NodeFactory

    factory = NodeFactory(library_system.get_node_registry(), MacroRegistry())

    results = factory.search_nodes("tick")

    tiers = [search_tier(info, "tick") or 0 for info in results]  # every result is found: never None
    assert len(set(tiers)) > 1, tiers  # more than one tier, or the order says nothing
    assert tiers == sorted(tiers)
    for tier in set(tiers):
        labels = [info.identity.label.lower() for info, t in zip(results, tiers, strict=True) if t == tier]
        assert labels == sorted(labels)
