"""Tests for editor-side @redraw_on / @react_on dispatch wiring (Step 5a).

Covers:

- discover_handlers walks the MRO, indexes by event type, tags kind
- subclass override without re-decoration drops the inherited subscription
- caching: same call returns identical dict; fresh class object rebuilds
- EditorWrapper._subscribe_event_handlers attaches one bus subscription
  per (event_type, method) binding after _instantiate
- @redraw_on handler invoking ``self.redraw()`` reaches the redraw callback
- @react_on handler does NOT trigger redraw
- multiple handlers on the same editor, same event, both fire
- handler exception is captured into state.error_runtime and the redraw
  is suppressed (no broken render after a failed handler)
- bus subscriptions are dropped on wrapper.cleanup()
- bus subscriptions are dropped on hot-reload, and re-subscription happens
  on the next _instantiate against the new class
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from haywire.core.errors import Refusal
from haywire.core.errors.ledger import ErrorLedger, get_error_ledger, set_error_ledger
from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType
from haywire.core.session.handlers import (
    HandlerBinding,
    discover_handlers,
    react_on,
    redraw_on,
)
from haywire.core.session.session import Session
from haywire.core.signals import Signal
from haywire.ui.editor.base import BaseEditor
from haywire.ui.editor.identity import SlotName
from haywire.ui.editor.registry import EditorRegistry
from haywire.ui.editor.wrapper import EditorWrapper

_FAKE_LIBRARY_IDENTITY = LibraryIdentity(
    label="fake",
    version="0.1",
    folder_path="/tmp/fake",
    module_name="fake",
    name="fake",
)


# ----------------------------------------------------------------------
# Test event types
# ----------------------------------------------------------------------


@dataclass(frozen=True)
class _SignalA(Signal):
    pass


@dataclass(frozen=True)
class _SignalB(Signal):
    pass


@dataclass(frozen=True)
class _SignalC(Signal):
    pass


# ----------------------------------------------------------------------
# Fixtures: real Session + editor wrapper helpers
# ----------------------------------------------------------------------


def _make_session() -> Session:
    session = Session(
        app_state=MagicMock(),
        workspace_manager=MagicMock(),
        dispatcher=MagicMock(),
    )
    # Decouple the wrapper's panel-registry resolution chain from the
    # auto-mock — these tests don't host panels; we want the wrapper to
    # cleanly skip the panel-bus subscription path rather than chase a
    # MagicMock.
    session.context.app = SimpleNamespace()
    return session


def _make_wrapper(editor_cls: Any, session: Session) -> EditorWrapper:
    return EditorWrapper(
        editor_key=getattr(editor_cls.class_identity, "registry_key", "test:editor"),
        editor_cls=editor_cls,
        registry=EditorRegistry(),
        session=session,
    )


def _identity(key: str = "test:editor") -> Any:
    """Structural stand-in for EditorIdentity (only a few fields are read)."""
    return SimpleNamespace(
        registry_key=key,
        label=key,
        default_slot=SlotName.EDIT,
        opens=None,
    )


# ----------------------------------------------------------------------
# discover_handlers
# ----------------------------------------------------------------------


class _OneRedrawHandler:
    class_identity = _identity()

    @redraw_on(_SignalA)
    def handle_a(self, ctx, event):
        pass


def test_discover_handlers_finds_redraw_on():
    index = discover_handlers(_OneRedrawHandler)
    assert list(index.keys()) == [_SignalA]
    assert index[_SignalA] == [HandlerBinding("handle_a", "redraw_on")]


class _MixedHandlers:
    class_identity = _identity()

    @redraw_on(_SignalA, _SignalB)
    def handle_state(self, ctx, event):
        pass

    @react_on(_SignalC)
    def handle_side(self, ctx, event):
        pass


def test_discover_handlers_indexes_multiple_event_types_per_decorator():
    index = discover_handlers(_MixedHandlers)
    assert set(index.keys()) == {_SignalA, _SignalB, _SignalC}
    assert index[_SignalA] == [HandlerBinding("handle_state", "redraw_on")]
    assert index[_SignalB] == [HandlerBinding("handle_state", "redraw_on")]
    assert index[_SignalC] == [HandlerBinding("handle_side", "react_on")]


class _StackedHandler:
    class_identity = _identity()

    @redraw_on(_SignalA)
    @react_on(_SignalB)
    def handle(self, ctx, event):
        pass


def test_discover_handlers_handles_stacked_decorators_on_one_method():
    index = discover_handlers(_StackedHandler)
    assert set(index.keys()) == {_SignalA, _SignalB}
    assert index[_SignalA] == [HandlerBinding("handle", "redraw_on")]
    assert index[_SignalB] == [HandlerBinding("handle", "react_on")]


class _BaseHandler:
    class_identity = _identity()

    @redraw_on(_SignalA)
    def from_base(self, ctx, event):
        pass

    @react_on(_SignalB)
    def reaction(self, ctx, event):
        pass


class _ChildExtends(_BaseHandler):
    class_identity = _identity()

    @redraw_on(_SignalC)
    def from_child(self, ctx, event):
        pass


def test_discover_handlers_walks_mro_to_pick_up_inherited_decorations():
    index = discover_handlers(_ChildExtends)
    assert set(index.keys()) == {_SignalA, _SignalB, _SignalC}
    # Order in the index reflects MRO walk (subclass-first). The base
    # methods land in their own bindings; not duplicated.
    assert HandlerBinding("from_base", "redraw_on") in index[_SignalA]
    assert HandlerBinding("reaction", "react_on") in index[_SignalB]
    assert HandlerBinding("from_child", "redraw_on") in index[_SignalC]


class _ChildOverridesWithoutDecorator(_BaseHandler):
    class_identity = _identity()

    def from_base(self, ctx, event):
        # No decorator — subscription should silently disappear.
        pass


def test_discover_handlers_drops_inherited_subscription_when_subclass_overrides_without_redecorating():
    index = discover_handlers(_ChildOverridesWithoutDecorator)
    # _SignalA had its only handler stripped; _SignalB still fires from the base.
    assert _SignalA not in index
    assert _SignalB in index
    assert index[_SignalB] == [HandlerBinding("reaction", "react_on")]


def test_discover_handlers_caches_result_on_class():
    first = discover_handlers(_OneRedrawHandler)
    second = discover_handlers(_OneRedrawHandler)
    assert first is second


def test_discover_handlers_fresh_class_rebuilds_cache():
    """A hot-reload produces a brand-new class object — the cache is
    attached to the old class only, so the new class computes its own.
    """

    class _Fresh:
        class_identity = _identity()

        @redraw_on(_SignalA)
        def handle(self, ctx, event):
            pass

    first = discover_handlers(_Fresh)

    class _FreshReload:
        class_identity = _identity()

        @redraw_on(_SignalA)
        def handle(self, ctx, event):
            pass

    second = discover_handlers(_FreshReload)
    assert first is not second
    # But the *content* still describes the same shape.
    assert list(first.keys()) == list(second.keys()) == [_SignalA]


def test_discover_handlers_returns_empty_for_undecorated_class():
    class _Plain:
        class_identity = _identity()

        def draw(self, ctx, container):
            pass

    assert discover_handlers(_Plain) == {}


# ----------------------------------------------------------------------
# EditorWrapper auto-subscribe behaviour
# ----------------------------------------------------------------------


class _StubEditorBase(BaseEditor):
    """Minimal concrete BaseEditor subclass usable as a parent in tests."""

    class_identity = _identity()

    def draw(self, context, container):
        pass


class _RedrawEditor(_StubEditorBase):
    class_identity = _identity("test:editor:redraw")

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.calls: list[tuple[str, Signal]] = []

    @redraw_on(_SignalA)
    def on_a(self, ctx, event):
        self.calls.append(("on_a", event))


def test_wrapper_subscribes_decorated_methods_after_instantiate():
    session = _make_session()
    wrapper = _make_wrapper(_RedrawEditor, session)
    assert wrapper._bus_unsubscribes == []

    assert wrapper._instantiate() is True
    assert len(wrapper._bus_unsubscribes) == 1


def test_wrapper_redraw_on_handler_triggers_wrapper_redraw():
    session = _make_session()
    wrapper = _make_wrapper(_RedrawEditor, session)
    assert wrapper._instantiate() is True

    redraw_calls: list[EditorWrapper] = []
    wrapper.set_redraw_callback(lambda w: redraw_calls.append(w))

    signal = _SignalA()
    session.publish(signal)

    assert wrapper.instance is not None
    assert cast(Any, wrapper.instance).calls == [("on_a", signal)]
    assert redraw_calls == [wrapper]


class _ReactEditor(_StubEditorBase):
    class_identity = _identity("test:editor:react")

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.calls: list[Signal] = []

    @react_on(_SignalB)
    def on_b(self, ctx, event):
        self.calls.append(event)


def test_wrapper_react_on_handler_does_not_trigger_redraw():
    session = _make_session()
    wrapper = _make_wrapper(_ReactEditor, session)
    assert wrapper._instantiate() is True

    redraw_calls: list[EditorWrapper] = []
    wrapper.set_redraw_callback(lambda w: redraw_calls.append(w))

    session.publish(_SignalB())

    assert wrapper.instance is not None
    assert len(cast(Any, wrapper.instance).calls) == 1
    assert redraw_calls == []  # react_on is side-effect only


class _MultiHandlerEditor(_StubEditorBase):
    class_identity = _identity("test:editor:multi")

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.log: list[str] = []

    @redraw_on(_SignalA)
    def first(self, ctx, event):
        self.log.append("first")

    @redraw_on(_SignalA)
    def second(self, ctx, event):
        self.log.append("second")


def test_wrapper_multiple_redraw_handlers_for_one_event_all_fire():
    """Both handlers fire; per the design decision in Step 5a we accept
    that this triggers wrapper.redraw() once per handler. The user
    explicitly dropped the once-per-pass coalescing requirement.
    """
    session = _make_session()
    wrapper = _make_wrapper(_MultiHandlerEditor, session)
    assert wrapper._instantiate() is True

    redraw_calls: list[EditorWrapper] = []
    wrapper.set_redraw_callback(lambda w: redraw_calls.append(w))

    session.publish(_SignalA())

    assert wrapper.instance is not None
    assert wrapper.instance.log == ["first", "second"]  # type: ignore[attr-defined]
    assert len(redraw_calls) == 2  # one redraw per @redraw_on handler


class _RaisingEditor(_StubEditorBase):
    class_identity = _identity("test:editor:raise")

    @redraw_on(_SignalA)
    def on_a(self, ctx, event):
        raise RuntimeError("intentional handler boom")


def test_wrapper_handler_exception_captures_error_runtime_and_suppresses_redraw():
    session = _make_session()
    wrapper = _make_wrapper(_RaisingEditor, session)
    assert wrapper._instantiate() is True
    assert wrapper.state.error_runtime is None

    redraw_calls: list[EditorWrapper] = []
    wrapper.set_redraw_callback(lambda w: redraw_calls.append(w))

    # Bus is error-isolated so this must not raise.
    session.publish(_SignalA())

    assert wrapper.state.error_runtime is not None
    assert redraw_calls == []  # do not redraw on failure


@pytest.fixture
def ledger() -> Iterator[ErrorLedger]:
    """A ledger of the test's own, so the entries it reads are the test's."""
    previous = get_error_ledger()
    fresh = ErrorLedger(max_entries=5)
    set_error_ledger(fresh)
    yield fresh
    set_error_ledger(previous)


def test_a_raising_editor_handler_is_recorded_once_in_the_error_ledger(ledger):
    """The wrapper's catch keeps the error from the bus, so it records it as the bus would (#406)."""
    session = _make_session()
    wrapper = _make_wrapper(_RaisingEditor, session)
    wrapper.on_focus()  # builds the editor, which subscribes its handlers

    session.publish(_SignalA())

    (entry,) = ledger.query().entries
    assert entry.operation == "Signal handler"
    assert entry.registry_key == "test:editor:raise"
    assert entry.details["signal"] == "_SignalA"
    assert entry.details["session_id"] == session.session_id


class _RefusingEditor(_StubEditorBase):
    class_identity = _identity("test:editor:refuse")

    @react_on(_SignalA)
    def on_a(self, ctx, event):
        raise Refusal("nope")


def test_a_refusal_in_an_editor_handler_is_recorded(ledger):
    """A subscriber has no user to refuse: ADR 0061 records a refusal on the bus as a failure."""
    session = _make_session()
    wrapper = _make_wrapper(_RefusingEditor, session)
    wrapper.on_focus()  # builds the editor, which subscribes its handlers

    session.publish(_SignalA())

    assert [e.operation for e in ledger.query().entries] == ["Signal handler"]


class _IndependentEditor(_StubEditorBase):
    class_identity = _identity("test:editor:independent")

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.calls = 0

    @redraw_on(_SignalA)
    def on_a(self, ctx, event):
        self.calls += 1


def test_wrapper_cleanup_drops_bus_subscriptions():
    session = _make_session()
    wrapper = _make_wrapper(_IndependentEditor, session)
    assert wrapper._instantiate() is True
    assert len(wrapper._bus_unsubscribes) == 1

    wrapper.cleanup()
    assert wrapper._bus_unsubscribes == []

    # Publishes after cleanup do not reach the (now-stale) instance.
    # The instance still exists in the test's reference, but the wrapper
    # has cleared its own _instance pointer; bus has no subscribers left.
    session.publish(_SignalA())
    # No exception, no reattach, no further calls.


def test_wrapper_hot_reload_re_subscribes_against_new_class():
    """After a successful CLASS_RELOADED event, the wrapper drops the old
    subscription and the next _instantiate() rebinds the new class.
    """
    session = _make_session()
    wrapper = _make_wrapper(_IndependentEditor, session)
    assert wrapper._instantiate() is True
    original_unsubs = list(wrapper._bus_unsubscribes)
    assert len(original_unsubs) == 1

    # Simulate hot-reload: build a fresh class object equivalent to the
    # original, fire CLASS_RELOADED through the wrapper's lifecycle handler.
    class _ReloadedEditor(_StubEditorBase):
        class_identity = _identity("test:editor:independent")

        def __init__(self, wrapper):
            super().__init__(wrapper)
            self.calls = 0

        @redraw_on(_SignalA)
        def on_a(self, ctx, event):
            self.calls += 1

    reload_event = LifeCycleEvent(
        event_type=LifeCycleEventType.CLASS_RELOADED,
        registry_key="test:editor:independent",
        affected_class=_ReloadedEditor,
        library_identity=_FAKE_LIBRARY_IDENTITY,
    )
    wrapper._on_lifecycle_event(reload_event)

    # Old subscriptions dropped immediately on the reload path.
    assert wrapper._bus_unsubscribes == []
    assert wrapper.instance is None
    assert wrapper.editor_cls is _ReloadedEditor

    # The next instantiate produces a fresh instance + new subscription.
    assert wrapper._instantiate() is True
    assert len(wrapper._bus_unsubscribes) == 1
    assert isinstance(wrapper.instance, _ReloadedEditor)

    # And the new instance is the one that receives events — the old
    # subscription is gone so only one call lands.
    session.publish(_SignalA())
    assert cast(Any, wrapper.instance).calls == 1


class _OneOf(_StubEditorBase):
    class_identity = _identity("test:editor:isolation:a")

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.calls = 0

    @redraw_on(_SignalA)
    def on_a(self, ctx, event):
        self.calls += 1


class _OtherOf(_StubEditorBase):
    class_identity = _identity("test:editor:isolation:b")

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self.calls = 0

    @redraw_on(_SignalA)
    def on_a(self, ctx, event):
        self.calls += 1


def test_two_wrappers_in_one_session_each_receive_events_independently():
    session = _make_session()
    w1 = _make_wrapper(_OneOf, session)
    w2 = _make_wrapper(_OtherOf, session)
    assert w1._instantiate() is True
    assert w2._instantiate() is True

    session.publish(_SignalA())
    assert cast(Any, w1.instance).calls == 1
    assert cast(Any, w2.instance).calls == 1

    # Cleaning up one doesn't affect the other.
    w1.cleanup()
    session.publish(_SignalA())
    assert w1.instance is None
    assert cast(Any, w2.instance).calls == 2


class _UndecoratedEditor(_StubEditorBase):
    class_identity = _identity("test:editor:plain")


def test_wrapper_with_no_decorated_methods_creates_no_subscriptions():
    session = _make_session()
    wrapper = _make_wrapper(_UndecoratedEditor, session)
    assert wrapper._instantiate() is True
    assert wrapper._bus_unsubscribes == []
