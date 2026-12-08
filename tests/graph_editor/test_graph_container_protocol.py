"""Tests for the GraphContainer base class shape.

GraphContainer is an ABC — a source library subclasses it to host a graph
in GraphEditor. These tests pin the contract so accidental drift gets
caught: which members are abstract, and that a dataclass subclass (the
shape GraphEntry uses) can actually be instantiated.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from haybale_graph_editor.protocols import GraphContainer


@dataclass
class _DummyContainer(GraphContainer):
    """Minimal dataclass subclass — mirrors how GraphEntry inherits."""

    editor: Any = field(default_factory=object)
    path: Path | None = None
    unsaved: bool = False

    @property
    def binding_id(self) -> str:
        return str(self.path) if self.path is not None else "unsaved"

    @property
    def display_name(self) -> str:
        return self.path.stem if self.path is not None else "Untitled"

    def save(self, save_as: Path | None = None) -> str | None:
        return None


def test_dataclass_subclass_is_instantiable():
    """A dataclass subclass supplying the abstract members constructs.

    Guards the ABC/dataclass trap: ``editor``/``path``/``unsaved`` must stay
    plain annotations on the base. Were they ``@abstractmethod`` properties,
    a dataclass field would NOT clear ``__abstractmethods__`` and every
    container would raise TypeError at construction.
    """
    c = _DummyContainer()
    assert isinstance(c, GraphContainer)
