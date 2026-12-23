"""MenuWidget with callable ``options`` (read again on open, optionally from the bag) and ``refresh``.

The expected values are the widget's docstring and ``resolve_options``': a callable is read
again each time the dropdown opens, with the bag that owns the field when it takes a positional
parameter; ``refresh`` runs its query off the UI thread when its button is clicked, and is then
the only update; the current value stays listed across a refresh.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.barn.builtin.types import STRING
from haywire.barn.builtin.widgets.basic_widgets import MenuWidget
from haywire.core.access import LevelMode
from haywire.core.settings import Settings, setting
from haywire.ui.widget.factory import setting_widget_model
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import draw, only, send
from tests.ui.widget.test_menu_widget_options import menu_port

pytestmark = [pytest.mark.unit, pytest.mark.anyio]

_SOURCES = {"ndi": ["n1"], "syphon": ["s1", "s2"], "omt": ["o1"]}


class _Sources(Settings):
    """A bag whose ``source`` list depends on its ``backend``, as a video input's does."""

    backend = setting[STRING]("syphon")
    source = setting[STRING](
        "s1", widget=MenuWidget.config(properties={"options": lambda bag: list(_SOURCES[bag.backend])})
    )
    with_default = setting[STRING](
        "o1",
        widget=MenuWidget.config(
            properties={"options": lambda bag=None: ["all"] if bag is None else ["o1"]}
        ),
    )
    bare = setting[STRING]("a", widget=MenuWidget.config(properties={"options": lambda: ["a"]}))


async def _menu(user: User, model: Any) -> tuple[MenuWidget, ui.select]:
    widget = await draw(user, lambda: MenuWidget(model))
    return widget, only(widget, ui.select)


def _on_bag(bag: Settings, name: str) -> Any:
    """The model the card draws a bag's field with; read-only, as no test here writes."""
    return setting_widget_model(bag, name, None, LevelMode.OPERATE)


def _open(user: User, select: ui.select) -> None:
    send(user, select, "popup-show")  # what Quasar sends when the user opens the dropdown


async def test_callable_options_are_read_again_when_the_dropdown_opens(user: User) -> None:
    found = ["a", "b"]
    _widget, select = await _menu(user, menu_port({"options": lambda: list(found)}))
    assert select.options == ["a", "b"]

    found.append("c")
    _open(user, select)

    assert select.options == ["a", "b", "c"]


async def test_static_options_are_not_read_again(user: User) -> None:
    declared = ["a", "b"]
    _widget, select = await _menu(user, menu_port({"options": declared}))

    declared.append("c")
    _open(user, select)

    assert select.options == ["a", "b"]


@pytest.mark.parametrize(
    ("options", "after"),
    [(["b"], ["b", "a"]), ({"b": "B"}, {"b": "B", "a": "a"})],
    ids=["list", "dict"],
)
async def test_the_current_value_stays_listed_when_the_new_options_lack_it(
    user: User, options: Any, after: Any
) -> None:
    found: list[Any] = [["a", "b"] if isinstance(options, list) else {"a": "A", "b": "B"}]
    port = menu_port({"options": lambda: found[0]})
    port.set_value("a")
    _widget, select = await _menu(user, port)

    found[0] = options
    _open(user, select)

    assert select.options == after
    assert select.value == "a"
    assert port.get_value() == "a"


async def test_a_one_argument_callable_receives_the_bag_and_follows_it(user: User) -> None:
    bag = _Sources()
    _widget, select = await _menu(user, _on_bag(bag, "source"))
    assert select.options == ["s1", "s2"]

    bag.backend = "ndi"
    _open(user, select)

    assert select.options == ["n1", "s1"], "the current value stays listed"


async def test_a_one_argument_callable_gets_none_without_a_bag(user: User) -> None:
    _widget, select = await _menu(
        user, menu_port({"options": lambda bag: ["all"] if bag is None else ["bag"]})
    )

    assert select.options == ["all"]


async def test_a_bag_parameter_with_a_default_also_receives_the_bag(user: User) -> None:
    """The spelling a library uses to work with a framework that calls ``options()`` bare."""
    _widget, select = await _menu(user, _on_bag(_Sources(), "with_default"))

    assert select.options == ["o1"]


async def test_a_callable_without_parameters_is_called_bare(user: User) -> None:
    _widget, select = await _menu(user, _on_bag(_Sources(), "bare"))

    assert select.options == ["a"]


def _refresh_button(widget: MenuWidget) -> ui.button:
    (button,) = [el for el in widget.ui_element.descendants() if isinstance(el, ui.button)]
    return button


async def test_refresh_shows_a_button_only_when_asked(user: User) -> None:
    plain, _select = await _menu(user, menu_port({"options": lambda: ["a"]}))
    assert not [el for el in plain.ui_element.descendants() if isinstance(el, ui.button)]

    asked, _select = await _menu(user, menu_port({"options": lambda: ["a"], "refresh": True}))
    assert _refresh_button(asked).props["icon"] == "refresh"


async def test_refresh_runs_the_query_with_the_bag_and_shows_its_result(user: User) -> None:
    queried: list[Any] = []

    def query(bag: Any) -> list[str]:
        queried.append(bag)
        return list(_SOURCES[bag.backend])

    class _Refreshed(Settings):
        backend = setting[STRING]("syphon")
        source = setting[STRING](
            "", widget=MenuWidget.config(properties={"options": lambda: [], "refresh": query})
        )

    bag = _Refreshed()
    widget, select = await _menu(user, _on_bag(bag, "source"))
    assert select.options == []
    assert queried == [], "drawing never runs the query"

    send(user, _refresh_button(widget), "click.stop")

    assert await eventually(lambda: select.options == ["s1", "s2"])
    assert queried == [bag]
    assert "loading" not in _refresh_button(widget).props


async def test_the_query_runs_off_the_ui_thread_while_the_button_shows_it_is_busy(user: User) -> None:
    """A query may block (a search of the network); the page goes on meanwhile."""
    gate = threading.Event()

    def query() -> list[str]:
        gate.wait(timeout=2.0)  # bounded: a query run on the UI thread would hold the loop
        return ["found"]

    widget, select = await _menu(user, menu_port({"options": lambda: [], "refresh": query}))

    send(user, _refresh_button(widget), "click.stop")

    assert await eventually(lambda: _refresh_button(widget).props.get("loading") is True)
    gate.set()
    assert await eventually(lambda: select.options == ["found"])
    assert "loading" not in _refresh_button(widget).props


async def test_with_refresh_opening_the_dropdown_keeps_what_refresh_found(user: User) -> None:
    widget, select = await _menu(user, menu_port({"options": lambda: [], "refresh": lambda: ["s1"]}))
    send(user, _refresh_button(widget), "click.stop")
    assert await eventually(lambda: select.options == ["s1"])

    _open(user, select)

    assert select.options == ["s1"]


async def test_refresh_true_calls_options_again(user: User) -> None:
    found = ["a"]
    widget, select = await _menu(user, menu_port({"options": lambda: list(found), "refresh": True}))
    found.append("b")

    send(user, _refresh_button(widget), "click.stop")

    assert await eventually(lambda: select.options == ["a", "b"])


async def test_a_failing_refresh_keeps_the_options_and_logs_the_failure(
    user: User, caplog: pytest.LogCaptureFixture
) -> None:
    failure = RuntimeError("network down")

    def query() -> list[str]:
        raise failure

    widget, select = await _menu(user, menu_port({"options": lambda: ["a"], "refresh": query}))

    with caplog.at_level(logging.WARNING):
        send(user, _refresh_button(widget), "click.stop")
        assert await eventually(
            lambda: any(r.exc_info is not None and r.exc_info[1] is failure for r in caplog.records)
        )

    assert select.options == ["a"]
    assert "loading" not in _refresh_button(widget).props


async def test_refresh_keeps_the_current_value_listed(user: User) -> None:
    port = menu_port({"options": lambda: ["a"], "refresh": lambda: ["b"]})
    port.set_value("a")
    widget, select = await _menu(user, port)

    send(user, _refresh_button(widget), "click.stop")

    assert await eventually(lambda: select.options == ["b", "a"])
    assert select.value == "a"
    assert port.get_value() == "a"
