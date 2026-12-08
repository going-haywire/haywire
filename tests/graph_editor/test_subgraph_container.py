"""SubgraphContainer: synthetic binding_id, and everything about the file delegating."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.protocols import GraphContainer, SubgraphContainer

pytestmark = pytest.mark.unit


class _FakeHost(GraphContainer):
    """A document container, standing in for a haystack entry."""

    def __init__(self, binding_id: str = "/tmp/graphs/main.haywire", unsaved: bool = False):
        self._binding_id = binding_id
        self.editor = MagicMock()
        self.path = Path(binding_id)
        self._unsaved = unsaved
        self.save_calls: list[Path | None] = []
        self.save_result: str | None = None

    @property
    def binding_id(self) -> str:
        return self._binding_id

    @property
    def display_name(self) -> str:
        return "main.haywire"

    @property
    def unsaved(self) -> bool:  # type: ignore[override]
        return self._unsaved

    def save(self, save_as: Path | None = None) -> str | None:
        self.save_calls.append(save_as)
        return self.save_result


def _definition(key: str = "sg_1", label: str = "Filter"):
    definition = MagicMock()
    definition.key = key
    definition.label = label
    return definition


def _container(host: GraphContainer | None = None, **kwargs) -> SubgraphContainer:
    return SubgraphContainer(host or _FakeHost(), _definition(**kwargs), MagicMock())


class TestIdentity:
    def test_nesting_stacks_the_keys(self):
        """A Group inside a Group is addressable, and says where it sits."""
        outer = _container(_FakeHost("/tmp/g.haywire"), key="sg_outer")
        inner = SubgraphContainer(outer, _definition(key="sg_inner"), MagicMock())

        assert inner.binding_id == "/tmp/g.haywire#sg_outer#sg_inner"

    def test_root_host_walks_past_every_subgraph(self):
        host = _FakeHost()
        outer = SubgraphContainer(host, _definition(key="a"), MagicMock())
        inner = SubgraphContainer(outer, _definition(key="b"), MagicMock())

        assert inner.root_host is host
        assert outer.root_host is host


class TestSavingDelegates:
    """A Group belongs to the host file, so nothing about saving is its own."""

    def test_a_nested_save_reaches_the_document_through_the_chain(self):
        host = _FakeHost()
        outer = SubgraphContainer(host, _definition(key="a"), MagicMock())
        inner = SubgraphContainer(outer, _definition(key="b"), MagicMock())

        inner.save()

        assert host.save_calls == [None]
