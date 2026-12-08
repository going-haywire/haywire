"""A widget's declared size box: ``@widget(min_width=, min_height=, max_height=)``.

Declaring a size box opts a widget out of content-driven intrinsic sizing — its
contents stop contributing to the node's size floor, so the resize gadget can
shrink the node past its content (an image viewer's natural pixel size, say)
down to the declared box. ``min_width`` alone contains the inline axis and lets
aspect-ratio content keep growing proportionally; adding ``min_height`` contains
both. See ``docs/components/widgets/widget-canon.md`` and the CSS contract in
``canvas.vue``.

The browser-side proof that the floor actually drops lives in
``tests/ui/harness/test_widget_size_box.py``; these are the Python-side plumbing
tests (declaration -> resolution -> stamped element).
"""

from __future__ import annotations

from typing import Any, cast

import pytest

from haywire.ui.widget.base import BaseWidget
from haywire.ui.widget.decorator import widget
from haywire.ui.widget.interface import IWidget
from haywire.ui.widget.sizing import (
    BOX_CLASS,
    stamp_size_declaration,
)


class _StubPort:
    """Minimal WidgetModel stand-in — BaseWidget only reads id/widget_config here."""

    def __init__(self, widget_config: dict | None = None) -> None:
        self.id = "port-1"
        self.widget_config = widget_config or {}


# ---------------------------------------------------------------------------
# Declaration — the @widget decorator carries the box onto WidgetIdentity
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Resolution — call-site config() overrides the class declaration
# ---------------------------------------------------------------------------


@widget(description="declares a box", min_width=160, min_height=90)
class _BoxedWidget(BaseWidget):
    def build(self):
        return None


def test_call_site_config_overrides_the_class_declaration():
    port = _StubPort({"min_width": 320, "max_height": 250})
    w = _BoxedWidget(cast(Any, port))
    assert w.min_width == 320  # overridden at the call site
    assert w.min_height == 90  # untouched keys keep the class value
    assert w.max_height == 250  # declared only at the call site


@pytest.mark.parametrize("field", ["min_width", "min_height", "max_height"])
def test_non_integer_declaration_is_rejected(field):
    """A CSS px value — a str would silently emit `--hw-...: 160pxpx`."""
    w = _BoxedWidget(cast(Any, _StubPort({field: "160px"})))
    with pytest.raises(TypeError, match=field):
        getattr(w, field)


# ---------------------------------------------------------------------------
# Stamping — declaration reaches the DOM as custom props + marker attributes
# ---------------------------------------------------------------------------


class _StubElement:
    """Records what the stamp writes, without a NiceGUI client/slot."""

    def __init__(self) -> None:
        self.marker_classes: set[str] = set()
        self.styles: list[str] = []

    def style(self, decls: str) -> _StubElement:
        self.styles.append(decls)
        return self

    def classes(self, add: str) -> _StubElement:
        self.marker_classes.update(add.split())
        return self


# ---------------------------------------------------------------------------
# The contract lives on IWidget, not BaseWidget
# ---------------------------------------------------------------------------


def test_a_bare_iwidget_implementation_carries_the_declaration():
    """Both halves of the declaration are IWidget-level state — the class default
    is class_identity, the override is what config() produces — so an
    implementation that skips BaseWidget still gets a size box, and the render
    path needs no isinstance narrowing.
    """

    @widget(description="bypasses BaseWidget entirely", min_width=200, min_height=120)
    class Bare(IWidget):
        def __init__(self, element):
            self.port = element

        def render(self):
            return None

    el = _StubElement()
    stamp_size_declaration(cast(Any, el), Bare(_StubPort()))

    assert BOX_CLASS in el.marker_classes
    style = "; ".join(el.styles)
    assert "--hw-widget-min-width: 200px" in style
    assert "--hw-widget-min-height: 120px" in style
