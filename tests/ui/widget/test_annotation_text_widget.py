"""AnnotationTextWidget: a note's text, edited in place on a double-click and written once on commit.

The expected behaviour is the widget's docstring: a double-click edits; a click elsewhere or the
save key keeps the new text; Esc discards it.
"""

from __future__ import annotations

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import STRING
from haywire.barn.builtin.widgets.annotation_text_widget import AnnotationTextWidget
from haywire.core.types.enums import PortType
from haywire.core.types.port import DataPort
from tests.ui.widget.on_page import draw, only, send, shown, type_text

pytestmark = [pytest.mark.unit, pytest.mark.anyio]


def _port(text: str) -> DataPort:
    port = DataPort(
        registry_id="text",
        registry_key=STRING.class_identity.registry_key,
        label="Text",
        id="text",
        type_cls=STRING,
        port_type=PortType.CONFIG,
    )
    port.set_value(text)
    return port


async def _editing(user: User, port: DataPort) -> tuple[AnnotationTextWidget, ui.textarea]:
    """The widget on a page, its note double-clicked."""
    widget = await draw(user, lambda: AnnotationTextWidget(port))
    send(user, widget.ui_element, "dblclick")
    return widget, only(widget, ui.textarea)


async def test_a_double_click_opens_the_editor_holding_the_text(user: User) -> None:
    widget = await draw(user, lambda: AnnotationTextWidget(_port("Hello")))
    editor = only(widget, ui.textarea)
    assert not shown(editor)

    send(user, widget.ui_element, "dblclick")

    assert shown(editor)
    assert editor.value == "Hello"


async def test_leaving_the_editor_writes_the_new_text_once_and_shows_it(user: User) -> None:
    port = _port("Hello")
    widget, editor = await _editing(user, port)
    type_text(user, editor, "Hello world")
    writes: list[object] = []
    port.data.on_changed += writes.append

    send(user, editor, "blur")
    send(user, editor, "blur")

    assert port.get_value() == "Hello world"
    assert len(writes) == 1
    assert not shown(editor)
    assert only(widget, ui.label).text == "Hello world"


async def test_the_save_key_keeps_the_new_text(user: User) -> None:
    """The keymap sends ``hw-commit`` before Ctrl+S, where a blur never arrives."""
    port = _port("Hello")
    _widget, editor = await _editing(user, port)
    type_text(user, editor, "Hello world")

    send(user, editor, "hw-commit")

    assert port.get_value() == "Hello world"


async def test_a_blur_after_the_save_key_writes_nothing_again(user: User) -> None:
    """The editor still blurs after the save key committed; by then the value may have moved on (an undo)."""
    port = _port("Hello")
    _widget, editor = await _editing(user, port)
    type_text(user, editor, "Hello world")
    send(user, editor, "hw-commit")
    port.set_value("Undone")

    send(user, editor, "blur")

    assert port.get_value() == "Undone"


async def test_esc_discards_the_new_text(user: User) -> None:
    port = _port("Hello")
    widget, editor = await _editing(user, port)
    type_text(user, editor, "Changed")

    send(user, editor, "keydown.esc")

    assert not shown(editor)
    assert port.get_value() == "Hello"
    assert only(widget, ui.label).text == "Hello"
    send(user, widget.ui_element, "dblclick")
    assert editor.value == "Hello", "the next edit starts from the stored text"


async def test_leaving_the_editor_unchanged_writes_nothing(user: User) -> None:
    port = _port("Hello")
    _widget, editor = await _editing(user, port)
    writes: list[object] = []
    port.data.on_changed += writes.append

    send(user, editor, "blur")

    assert writes == []


async def test_a_refused_commit_shows_the_stored_text(user: User) -> None:
    """An edge's value stands in front of the own value, so the note's write is refused."""
    port = _port("Hello")
    port.data.set_value("Hello", source_id="e1")  # as an edge delivers its value
    widget, editor = await _editing(user, port)
    type_text(user, editor, "Refused")

    send(user, editor, "blur")

    assert port.data.get_own_value() == "Hello"
    assert only(widget, ui.label).text == "Hello"


async def test_an_empty_note_shows_a_dimmed_hint_until_it_has_text(user: User) -> None:
    port = _port("Hello")
    widget = await draw(user, lambda: AnnotationTextWidget(port))
    label = only(widget, ui.label)
    assert "font-style" not in label.style

    port.set_value("")
    assert label.text
    assert label.style.get("font-style") == "italic"
    assert label.style.get("opacity") == "0.5"

    port.set_value("Back")
    assert label.text == "Back"
    assert "font-style" not in label.style
    assert "opacity" not in label.style


async def test_a_press_on_the_shown_text_drags_the_card(user: User) -> None:
    """The canvas drags a node by ``.drag-handle`` and leaves a press inside ``.widget-container`` alone."""
    widget = await draw(user, lambda: AnnotationTextWidget(_port("Hello")))

    assert "drag-handle" in only(widget, ui.label).classes
    assert "widget-container" not in widget.ui_element.classes
