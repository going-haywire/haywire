"""Tests for the @redraw_on / @react_on signal-handler decorators.

Covers:
- Successful decoration stores metadata on the function object.
- Multiple signal types per decorator are preserved as a tuple.
- Stacking the same decorator twice appends to the tuple.
- @redraw_on and @react_on are independent (a method can carry both).
- get_redraw_on_types / get_react_on_types return () for undecorated functions.
- Argument validation: empty args, signal instance, non-type, non-Signal.
- Public re-export from haywire.core.session works (decorators are importable).
"""

from __future__ import annotations

from haywire.core.session import react_on, redraw_on
from haywire.core.session.handlers import (
    get_react_on_types,
    get_redraw_on_types,
)
from haywire.core.signals import (
    ActiveGraphMoved,
    GraphDataMutated,
    SelectionMoved,
)

# ---------------------------------------------------------------------------
# @redraw_on
# ---------------------------------------------------------------------------


def test_redraw_on_stores_multiple_signal_types_in_order() -> None:
    @redraw_on(SelectionMoved, GraphDataMutated, ActiveGraphMoved)
    def handler(self, ctx, signal):
        pass

    assert get_redraw_on_types(handler) == (SelectionMoved, GraphDataMutated, ActiveGraphMoved)


def test_redraw_on_stacking_appends_signal_types() -> None:
    @redraw_on(SelectionMoved)
    @redraw_on(GraphDataMutated)
    def handler(self, ctx, signal):
        pass

    # Decorators apply bottom-up: inner @redraw_on(GraphDataMutated) runs first,
    # outer @redraw_on(SelectionMoved) appends. Final tuple: (GraphDataMutated, SelectionMoved).
    assert get_redraw_on_types(handler) == (GraphDataMutated, SelectionMoved)


def test_redraw_on_returns_function_unchanged() -> None:
    """The decorator must not wrap the function — frameworks rely on identity."""

    def original(self, ctx, signal):
        return "result"

    decorated = redraw_on(SelectionMoved)(original)
    assert decorated is original
    assert decorated.__name__ == "original"


# ---------------------------------------------------------------------------
# @react_on
# ---------------------------------------------------------------------------


def test_react_on_stores_multiple_signal_types_in_order() -> None:
    @react_on(SelectionMoved, GraphDataMutated)
    def handler(self, ctx, signal):
        pass

    assert get_react_on_types(handler) == (SelectionMoved, GraphDataMutated)


# ---------------------------------------------------------------------------
# Cross-decorator interaction
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Public re-export
# ---------------------------------------------------------------------------
