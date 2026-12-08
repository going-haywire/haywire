# tests/ui/panel/test_panel_decorator.py
"""@panel(surface=..., hosts=...) — validation and identity."""

from __future__ import annotations

import pytest

from haywire.core.signals import GraphDataMutated, SelectionMoved
from haywire.ui.panel import BasePanel, panel
from haywire.ui.surface import Surface


class _DummySurface(Surface):
    id = "decorator_test_surface"


class _NestedSurface(Surface):
    id = "decorator_test_nested"


def test_panel_surface_must_subclass_surface():
    class _NotASurface:
        pass

    with pytest.raises(TypeError, match="surface"):

        @panel(
            surface=_NotASurface,
            label="Bad",
        )
        class P(BasePanel):
            def draw(self, ctx, layout):
                pass


def test_panel_hosts_entries_must_subclass_surface():
    class _NotASurface:
        pass

    with pytest.raises(TypeError, match="hosts"):

        @panel(
            surface=_DummySurface,
            hosts=(_NotASurface,),
            label="Bad",
        )
        class P(BasePanel):
            def draw(self, ctx, layout):
                pass


def test_panel_surface_is_required():
    with pytest.raises(ValueError, match="surface"):

        @panel(label="No surface")
        class P(BasePanel):
            def draw(self, ctx, layout):
                pass


def test_panel_label_is_required():
    with pytest.raises(ValueError, match="label"):

        @panel(
            surface=_DummySurface,
            # label missing
        )
        class P(BasePanel):
            def draw(self, ctx, layout):
                pass


# ---------------------------------------------------------------------------
# redraw_on= (event-bus redesign, PR #1, Step 3)
# ---------------------------------------------------------------------------


def test_panel_redraw_on_accepts_multiple_event_types_in_order():
    @panel(
        surface=_DummySurface,
        label="Two events",
        redraw_on=(SelectionMoved, GraphDataMutated),
    )
    class P(BasePanel):
        def draw(self, ctx, layout):
            pass

    assert P.class_identity.redraw_on == (SelectionMoved, GraphDataMutated)


def test_panel_redraw_on_rejects_signal_instance():
    """Passing an instance instead of the class is a common mistake."""
    with pytest.raises(TypeError, match="not a type"):

        @panel(
            surface=_DummySurface,
            label="Bad",
            redraw_on=(SelectionMoved(),),
        )
        class P(BasePanel):
            def draw(self, ctx, layout):
                pass


def test_panel_redraw_on_rejects_non_signal_type():
    class NotASignal:
        pass

    with pytest.raises(TypeError, match="not a Signal subclass"):

        @panel(
            surface=_DummySurface,
            label="Bad",
            redraw_on=(NotASignal,),
        )
        class P(BasePanel):
            def draw(self, ctx, layout):
                pass
