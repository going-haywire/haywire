"""BaseWidget.set_enabled(bool), as its docstring says, on a library author's widget:

- a root NiceGUI can disable (a ``DisableableElement``): Quasar's ``:disable`` prop toggles;
- a plain container root: design-guide §2.11's style is added, and removed again on re-enable
  (``style("")`` does not clear on NiceGUI 3.x, which is why the pair exists);
- an unrendered or cleaned-up widget: a silent no-op.

The panel calls it when a promoted row changes state (``render_utils._resolve_widget_instance``).
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.ui.widget.base import BaseWidget
from tests.ui.widget._sync_fixtures import make_float_port
from tests.ui.widget.on_page import draw

pytestmark = pytest.mark.unit


class _NumberRootWidget(BaseWidget):
    """Its root is a ``ui.number``, which NiceGUI can disable."""

    def build(self) -> Any:
        return ui.number(value=0.0)


class _ContainerRootWidget(BaseWidget):
    """Its root is a plain div, which NiceGUI cannot disable."""

    def build(self) -> Any:
        with ui.element("div") as root:
            ui.number(value=0.0)
        return root


@pytest.mark.anyio
async def test_a_disableable_root_is_disabled_and_enabled_again(user: User) -> None:
    widget = await draw(user, lambda: _NumberRootWidget(make_float_port()))
    root = widget.ui_element

    widget.set_enabled(False)
    assert root.props.get("disable") is True

    widget.set_enabled(True)
    assert root.props.get("disable") is False


@pytest.mark.anyio
async def test_a_container_root_is_dimmed_and_its_style_removed_again(user: User) -> None:
    widget = await draw(user, lambda: _ContainerRootWidget(make_float_port()))
    root = widget.ui_element

    widget.set_enabled(False)
    assert root.style.get("opacity") == "0.5"
    assert root.style.get("pointer-events") == "none"

    widget.set_enabled(True)
    assert "opacity" not in root.style
    assert "pointer-events" not in root.style


def test_before_render_it_does_nothing() -> None:
    widget = _NumberRootWidget(make_float_port())

    widget.set_enabled(False)

    assert widget.ui_element is None


@pytest.mark.anyio
async def test_after_cleanup_it_does_nothing(user: User) -> None:
    widget = await draw(user, lambda: _NumberRootWidget(make_float_port()))
    root = widget.ui_element
    widget.cleanup()

    widget.set_enabled(False)

    assert "disable" not in root.props
