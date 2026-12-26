"""What ``@redraw_on`` and ``@react_on`` take: signal classes alone, a second of a kind adding to the first.

What a handler does once it is declared (it runs, redraws or does not, in the background, from a
base class, after a reload) is ``test_editor_handlers.py``'s. This file holds the two rules of the
decorators themselves:

- **A refusal at decoration.** A decorator runs as its module loads, so a wrong argument is a
  ``TypeError`` there, before any signal is published. These tests call the decorators as a
  library module does, with no editor and no page: the rule is the decorator's, and the earliest
  place an author meets it.
- **Stacking.** A method under two ``@redraw_on`` (or two ``@react_on``) hears the signals of both.
  It is shown on the page, as ``test_editor_handlers.py`` shows a handler: the studio's real shell
  for a real session draws an editor of a library of the test's own, which shows how often it drew
  and what it heard.

The expected values come from the decorators' docstrings: "passing an instance or non-signal type
raises ``TypeError``", and ``validate_signal_types``' "an empty ``args`` raises ``TypeError``". The
stacking rule's only source is the code (the decorator appends to what an earlier one stored, its
comment "Allow stacking"): a characterization.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import Any

import pytest

from haywire.core.session import react_on, redraw_on
from haywire.core.signals import Reveal, SelectionMoved
from haywire.ui.editor.identity import SlotName
from tests.ui.editors.on_editor import text_in
from tests.ui.slots.on_slot import EDITOR_PRELUDE, EditorLibrary, binding, editor_library_in

pytestmark = pytest.mark.anyio

EDIT = SlotName.EDIT


class NotASignal:
    """A class that is no signal."""


_DECORATORS = [redraw_on, react_on]


@pytest.mark.parametrize("decorator", _DECORATORS, ids=["redraw_on", "react_on"])
def test_a_decorator_given_no_signal_is_refused(decorator: Callable[..., Any]):
    with pytest.raises(TypeError, match=decorator.__name__):
        decorator()


@pytest.mark.parametrize("decorator", _DECORATORS, ids=["redraw_on", "react_on"])
@pytest.mark.parametrize(
    ("argument", "named"),
    [(SelectionMoved(), "SelectionMoved"), (NotASignal, "NotASignal")],
    ids=["an-instance", "a-class-that-is-no-signal"],
)
def test_a_decorator_given_anything_but_a_signal_class_is_refused_naming_it(
    decorator: Callable[..., Any], argument: Any, named: str
):
    """The instance is the common mistake: the class is what a handler subscribes to."""
    with pytest.raises(TypeError, match=named):
        decorator(SelectionMoved, argument)


_STACKED = (
    EDITOR_PRELUDE
    + '''
from dataclasses import dataclass

from haywire.api.workbench import Signal, react_on, redraw_on


@dataclass(frozen=True)
class Ping(Signal):
    pass


@dataclass(frozen=True)
class Pong(Signal):
    pass


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Stacked")
class Stacked(BaseEditor):
    """Shows how often it drew and what its two stacked handlers heard."""

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.draws = 0
        self.heard = []
        self._heard = None

    def draw(self, context, container):
        self.draws += 1
        with container:
            ui.label(str(self.draws)).props("data-mark=draws")
            self._heard = ui.label(" ".join(self.heard)).props("data-mark=heard")

    @redraw_on(Ping)
    @redraw_on(Pong)
    def redraws(self, ctx, signal):
        self.heard.append("redraws:" + type(signal).__name__)

    @react_on(Ping)
    @react_on(Pong)
    def reacts(self, ctx, signal):
        self.heard.append("reacts:" + type(signal).__name__)
        self._heard.set_text(" ".join(self.heard))
'''
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editor, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("decorators"), {"stacked": _STACKED}
    ) as library:
        yield library


@pytest.mark.integration
@pytest.mark.parametrize("signal", ["Ping", "Pong"], ids=["the-outer-decorators", "the-inner-decorators"])
async def test_a_method_under_two_decorators_of_one_kind_hears_the_signals_of_both(
    studio_user, studio, open_shell, editors, signal: str
):
    """``redraws`` draws the editor again, and ``reacts`` writes what both heard to the page."""
    stacked = editors.editor("stacked", "Stacked")
    await open_shell()
    with studio_user:
        studio.session.publish(Reveal(editor=stacked))

        studio.session.publish(getattr(editors.module("stacked"), signal)())

    tab = binding(stacked)
    assert text_in(studio_user, EDIT, tab, "draws") == "2"
    assert sorted(text_in(studio_user, EDIT, tab, "heard").split()) == [
        f"reacts:{signal}",
        f"redraws:{signal}",
    ]
