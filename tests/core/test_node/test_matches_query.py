"""Node search: which nodes a typed query finds (#488).

``matches_query`` decides it for the canvas node search and the New Node wizard alike.
"""

from __future__ import annotations

import pytest

from haywire.core.node.identity import NodeIdentity
from haywire.core.node.info import NodeInfo, matches_query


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
    assert matches_query(IMAGE_EVENT, query)


def test_every_word_must_occur():
    assert not matches_query(IMAGE_EVENT, "image audio")


def test_each_word_may_occur_in_a_different_field():
    """The word frame is only in the description, camera only in a tag."""
    node = _info("Image Event", description="Fires when a frame arrives", tags=("camera",))

    assert matches_query(node, "camera frame")


def test_a_word_matches_inside_a_longer_word():
    assert matches_query(IMAGE_EVENT, "imag even")


@pytest.mark.parametrize("query", ["", "   "])
def test_a_query_without_words_matches_every_node(query):
    assert matches_query(IMAGE_EVENT, query)
