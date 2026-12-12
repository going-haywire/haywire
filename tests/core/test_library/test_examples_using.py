"""The examples of every loaded library that place a node, read from the library indexes (#489)."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.integration


def test_a_node_lists_the_examples_of_other_libraries_that_place_it(library_system):
    """haybale-example's example places Core's Print node: Print's Component Detail lists it."""
    examples = library_system.get_node_factory().examples_using("haybale-core:node:PrintNode")

    found = {(example.library, example.path) for example in examples}
    assert ("haybale-example", "path_demo.haywire") in found
    example = next(e for e in examples if e.path == "path_demo.haywire")
    assert example.uses["haybale-core:node:PrintNode"] == ["exec", "message"]
    assert example.source.examples == "examples/haybale-example/"


def test_a_node_no_example_places_lists_none(library_system):
    assert library_system.get_node_factory().examples_using("haybale-example:node:FillDemoNode") == []
