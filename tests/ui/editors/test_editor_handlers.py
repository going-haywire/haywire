"""An editor's ``@redraw_on`` and ``@react_on`` handlers, as its tab answers the signals the session carries.

The studio's real shell is drawn for a real session (``tests/studio/real_shell.py``). The editors are
a library of the test's own, scanned into the session's editor registry once for the file; its
module declares the signals (``Ping``, ``Pong``, ``Other``) and the test publishes them on the
session's bus. Each editor shows how often it drew (``draws``) and what its handlers heard
(``heard``), so a test reads both off the page.

The expected values come from:

- the docstrings of ``@redraw_on`` ("the framework calls the handler, then triggers
  ``self.wrapper.redraw()``. Each handler that runs redraws once ... A handler that raises gets no
  redraw; its error is recorded in the error ledger") and ``@react_on`` ("calls the handler — and
  does *nothing else*"), and of ``handlers.py``: both kinds "fire regardless of whether the
  editor's wrapper is the active tab";
- ``discover_handlers``' docstring: decorated methods are found "anywhere in the inheritance
  chain", and "a subclass that redefines an inherited decorated method *without* re-decorating
  effectively removes its subscriptions";
- ``EditorWrapper._subscribe_event_handlers``: a handler that raises, a ``Refusal`` included, "is
  recorded in the error ledger as a ``Signal handler`` failure ... no redraw follows, and the next
  handler still fires"; ADR 0061 records a refusal on the bus as a failure;
- the editor canon: "a hot reload of the editor's class" reaches the editor, and ``BaseEditor.cleanup``:
  "The framework drops the subscriptions of the ``@redraw_on`` / ``@react_on`` handlers itself".
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.di.context import get_error_ledger
from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.editors.on_editor import failures, reload_editors, text_in
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    binding,
    click_tab,
    close_button,
    editor_library_in,
    tabs_in,
)
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

EDIT = SlotName.EDIT

_SIGNALS = """
from dataclasses import dataclass

from haywire.api.workbench import Signal, react_on, redraw_on
from haywire.core.errors import Refusal


@dataclass(frozen=True)
class Ping(Signal):
    pass


@dataclass(frozen=True)
class Pong(Signal):
    pass


@dataclass(frozen=True)
class Other(Signal):
    pass


#: Each handler run, by the editor's binding, for a tab that has gone and can show nothing.
LOG = []


class _Showing(BaseEditor):
    \"\"\"Shows how often it drew and what its handlers heard; ``hear`` updates the page at once.\"\"\"

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.draws = 0
        self.heard = []
        self._heard = None

    def hear(self, what):
        self.heard.append(what)
        LOG.append((self.wrapper.editor_binding_id, what))
        if self._heard is not None:
            self._heard.set_text(" ".join(self.heard))

    def draw(self, context, container):
        self.draws += 1
        with container:
            ui.label(str(self.draws)).props("data-mark=draws")
            self._heard = ui.label(" ".join(self.heard)).props("data-mark=heard")
"""

_HANDLERS = (
    EDITOR_PRELUDE
    + _SIGNALS
    + """

@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Redraws")
class Redraws(_Showing):
    @redraw_on(Ping)
    def on_ping(self, ctx, signal):
        self.heard.append("ping")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Reacts")
class Reacts(_Showing):
    @react_on(Ping)
    def on_ping(self, ctx, signal):
        self.hear("ping")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Twice")
class Twice(_Showing):
    @redraw_on(Ping)
    def first(self, ctx, signal):
        self.heard.append("first")

    @redraw_on(Ping)
    def second(self, ctx, signal):
        self.heard.append("second")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Several")
class Several(_Showing):
    @redraw_on(Ping, Pong)
    def on_either(self, ctx, signal):
        self.heard.append(type(signal).__name__)

    @redraw_on(Other)
    @react_on(Ping)
    def stacked(self, ctx, signal):
        self.hear("stacked:" + type(signal).__name__)


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Base")
class Base(_Showing):
    @redraw_on(Ping)
    def from_base(self, ctx, signal):
        self.heard.append("base")

    @react_on(Pong)
    def reaction(self, ctx, signal):
        self.hear("reaction")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Child")
class Child(Base):
    @redraw_on(Other)
    def from_child(self, ctx, signal):
        self.heard.append("child")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Overrides")
class Overrides(Base):
    def from_base(self, ctx, signal):
        self.heard.append("override")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Faulty")
class Faulty(_Showing):
    @redraw_on(Ping)
    def fails(self, ctx, signal):
        raise RuntimeError("handler failed")

    @react_on(Ping)
    def after(self, ctx, signal):
        self.hear("after")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Refuses")
class Refuses(_Showing):
    @react_on(Ping)
    def refuses(self, ctx, signal):
        raise Refusal("not now")
"""
)

_RELOADABLE = (
    EDITOR_PRELUDE
    + _SIGNALS
    + """

@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Live")
class Live(_Showing):
    @redraw_on(Ping)
    def on_ping(self, ctx, signal):
        self.heard.append("{version}")

    def draw(self, context, container):
        super().draw(context, container)
        with container:
            mark("{version}")
"""
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("handlers"), {"handlers": _HANDLERS}
    ) as library:
        yield library


@pytest.fixture
def signals(editors: EditorLibrary) -> Iterator[Any]:
    """The module of the file's editors, which declares the signals; its ``LOG`` emptied after the test."""
    module = editors.module("handlers")
    yield module
    module.LOG.clear()


async def _show(user: Any, studio: Any, open_shell: Any, editors: EditorLibrary, *names: str) -> list[Any]:
    """Open the shell and reveal each of the editors ``names``; the last is in front. Return the classes."""
    classes = [editors.editor("handlers", name) for name in names]
    await open_shell()
    for cls in classes:
        with user:
            studio.session.publish(Reveal(editor=cls))
    return classes


def _publish(user: Any, studio: Any, signal: Any) -> None:
    with user:
        studio.session.publish(signal)


def _seen(user: Any, editor: Any) -> tuple[str, str]:
    """What the tab of ``editor`` shows: how often it drew, and what its handlers heard."""
    tab = binding(editor)
    return text_in(user, EDIT, tab, "draws"), text_in(user, EDIT, tab, "heard")


# =============================================================================
# A redraw, or a side effect
# =============================================================================


async def test_a_redraw_on_handler_runs_and_its_editor_draws_again(
    studio_user, studio, open_shell, editors, signals
):
    (redraws,) = await _show(studio_user, studio, open_shell, editors, "Redraws")
    assert _seen(studio_user, redraws) == ("1", "")

    _publish(studio_user, studio, signals.Ping())

    assert _seen(studio_user, redraws) == ("2", "ping")


async def test_a_react_on_handler_runs_and_its_editor_does_not_draw_again(
    studio_user, studio, open_shell, editors, signals
):
    (reacts,) = await _show(studio_user, studio, open_shell, editors, "Reacts")

    _publish(studio_user, studio, signals.Ping())

    assert _seen(studio_user, reacts) == ("1", "ping")


async def test_each_redraw_on_handler_of_a_signal_redraws_its_editor_once(
    studio_user, studio, open_shell, editors, signals
):
    """Two handlers on one signal draw it twice; the canon says to give a signal one handler."""
    (twice,) = await _show(studio_user, studio, open_shell, editors, "Twice")

    _publish(studio_user, studio, signals.Ping())

    assert _seen(studio_user, twice) == ("3", "first second")


async def test_a_handler_hears_only_the_signals_it_declares(
    studio_user, studio, open_shell, editors, signals
):
    """``Redraws`` declares ``Ping`` alone: a ``Pong`` draws nothing."""
    (redraws,) = await _show(studio_user, studio, open_shell, editors, "Redraws")

    _publish(studio_user, studio, signals.Pong())

    assert _seen(studio_user, redraws) == ("1", "")


async def test_one_handler_hears_each_signal_its_decorator_lists(
    studio_user, studio, open_shell, editors, signals
):
    (several,) = await _show(studio_user, studio, open_shell, editors, "Several")

    _publish(studio_user, studio, signals.Pong())

    assert _seen(studio_user, several) == ("2", "Pong")


@pytest.mark.parametrize(
    ("signal", "seen"),
    [("Other", ("2", "stacked:Other")), ("Ping", ("2", "Ping stacked:Ping"))],
    ids=["its-redraw", "its-reaction"],
)
async def test_a_handler_under_both_decorators_redraws_for_one_and_reacts_to_the_other(
    studio_user, studio, open_shell, editors, signals, signal: str, seen: tuple[str, str]
):
    """``stacked`` is ``@redraw_on(Other)`` over ``@react_on(Ping)``; ``on_either`` redraws on ``Ping``."""
    (several,) = await _show(studio_user, studio, open_shell, editors, "Several")

    _publish(studio_user, studio, getattr(signals, signal)())

    assert _seen(studio_user, several) == seen


async def test_a_tab_in_the_background_still_hears_its_signals(
    studio_user, studio, open_shell, editors, signals
):
    """It is drawn when it comes forward with what it heard behind: it is current, not stale."""
    reacts, redraws = await _show(studio_user, studio, open_shell, editors, "Reacts", "Redraws")

    _publish(studio_user, studio, signals.Ping())

    assert _seen(studio_user, reacts) == ("1", "ping")
    click_tab(studio_user, EDIT, binding(reacts))
    assert _seen(studio_user, reacts) == ("1", "ping")
    assert _seen(studio_user, redraws) == ("2", "ping")


# =============================================================================
# Handlers a base class declares
# =============================================================================


@pytest.mark.parametrize(
    ("signal", "seen"),
    [("Ping", ("2", "base")), ("Pong", ("1", "reaction")), ("Other", ("2", "child"))],
    ids=["base-redraw", "base-reaction", "own"],
)
async def test_an_editor_hears_the_handlers_its_base_class_declares(
    studio_user, studio, open_shell, editors, signals, signal: str, seen: tuple[str, str]
):
    """``Base`` is an editor too, and its tab opens first, so its handlers are found first."""
    _base, child = await _show(studio_user, studio, open_shell, editors, "Base", "Child")

    _publish(studio_user, studio, getattr(signals, signal)())

    assert _seen(studio_user, child) == seen


async def test_a_method_redefined_without_its_decorator_hears_nothing(
    studio_user, studio, open_shell, editors, signals
):
    """``Overrides`` redefines ``from_base`` undecorated; the base's other handler still hears ``Pong``."""
    (overrides,) = await _show(studio_user, studio, open_shell, editors, "Overrides")

    _publish(studio_user, studio, signals.Ping())
    assert _seen(studio_user, overrides) == ("1", "")

    _publish(studio_user, studio, signals.Pong())
    assert _seen(studio_user, overrides) == ("1", "reaction")


# =============================================================================
# A handler that fails
# =============================================================================


async def test_a_failing_handler_draws_nothing_is_recorded_once_and_the_next_handler_runs(
    studio_user, studio, open_shell, editors, signals
):
    (faulty,) = await _show(studio_user, studio, open_shell, editors, "Faulty")
    since = get_error_ledger().current_seq

    _publish(studio_user, studio, signals.Ping())

    assert _seen(studio_user, faulty) == ("1", "after")
    (entry,) = failures(since, faulty)
    assert entry.operation == "Signal handler"
    assert entry.details["signal"] == "Ping"
    assert entry.details["session_id"] == studio.session.session_id


async def test_a_refusal_from_a_handler_is_recorded_as_a_failure(
    studio_user, studio, open_shell, editors, signals
):
    """A subscriber has no user to refuse (ADR 0061), so its refusal is a failure in the ledger."""
    (refuses,) = await _show(studio_user, studio, open_shell, editors, "Refuses")
    since = get_error_ledger().current_seq

    _publish(studio_user, studio, signals.Ping())

    assert [entry.operation for entry in failures(since, refuses)] == ["Signal handler"]


# =============================================================================
# A tab that closes, an editor that reloads
# =============================================================================


async def test_a_closed_tab_hears_nothing_and_the_tab_left_open_still_hears(
    studio_user, studio, open_shell, editors, signals
):
    redraws, reacts = await _show(studio_user, studio, open_shell, editors, "Redraws", "Reacts")
    button = close_button(studio_user, EDIT, binding(reacts))
    assert button is not None
    click(studio_user, button)
    assert await eventually(lambda: tabs_in(studio_user, EDIT) == [binding(redraws)])

    _publish(studio_user, studio, signals.Ping())

    assert signals.LOG == []
    assert _seen(studio_user, redraws) == ("2", "ping")


async def test_an_open_tab_whose_editor_reloads_hears_with_the_new_handler_alone(
    studio_user, studio, open_shell, editor_library
):
    """A reload swaps the class under the tab: the tab draws the new one, and only its handler runs."""
    library = editor_library({"live": _RELOADABLE.replace("{version}", "v1")})
    live = library.editor("live", "Live")
    await open_shell()
    with studio_user:
        studio.session.publish(Reveal(editor=live))

    old = library.module("live")
    with studio_user:
        reload_editors(library, "live", _RELOADABLE.replace("{version}", "v2"))
    new = library.module("live")
    assert await eventually(lambda: text_in(studio_user, EDIT, binding(live), "v2") == "v2")

    _publish(studio_user, studio, old.Ping())
    assert text_in(studio_user, EDIT, binding(live), "heard") == ""

    _publish(studio_user, studio, new.Ping())
    assert text_in(studio_user, EDIT, binding(live), "heard") == "v2"
