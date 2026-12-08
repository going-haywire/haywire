# tests/ui/test_editor_registry.py
"""Tests for the EditorRegistry and @editor decorator."""

from __future__ import annotations

import pytest

from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType
from haywire.ui.editor.base import BaseEditor
from haywire.ui.editor.decorator import editor
from haywire.ui.editor.identity import OpenBehavior, SlotName
from haywire.ui.editor.registry import EditorRegistry

_FAKE_LIBRARY_IDENTITY = LibraryIdentity(
    label="fake",
    version="0.1",
    folder_path="/tmp/fake",
    module_name="fake",
    name="fake",
)


# ---------------------------------------------------------------------------
# Minimal concrete editor for testing
# ---------------------------------------------------------------------------


@editor(
    registry_id="test_editor",
    # Intentionally a bare string: test_default_slot asserts the decorator
    # coerces it to SlotName.EDIT. Every other editor here uses the enum.
    label="Test Editor",
    icon="star",
    default_slot="edit",
    description="An editor for unit tests.",
)
class _TestEditor(BaseEditor):
    def draw(self, context, container):
        pass


@editor(
    registry_id="test_left_editor",
    label="Test Left Editor",
    default_slot=SlotName.ACTION,
)
class _TestLeftEditor(BaseEditor):
    def draw(self, context, container):
        pass


class _NotDecoratedEditor(BaseEditor):
    """BaseEditor subclass without @editor — should NOT pass _class_filter."""

    def draw(self, context, container):
        pass


# ---------------------------------------------------------------------------
# @editor decorator tests
# ---------------------------------------------------------------------------


class TestEditorDecorator:
    def test_default_slot(self):
        # The decorator coerces the bare "edit" string (above) to the enum.
        assert _TestEditor.class_identity.default_slot is SlotName.EDIT


# ---------------------------------------------------------------------------
# EditorRegistry tests
# ---------------------------------------------------------------------------


class TestEditorTypeRegistry:
    def setup_method(self):
        self.registry = EditorRegistry()

    def test_register_and_get(self):
        self.registry._register_class(_TestEditor, library_identity=_FAKE_LIBRARY_IDENTITY)
        key = _TestEditor.class_identity.registry_key
        assert self.registry.get(key) is _TestEditor

    def test_unregister_removes_class(self):
        self.registry._register_class(_TestEditor, library_identity=_FAKE_LIBRARY_IDENTITY)
        key = _TestEditor.class_identity.registry_key
        self.registry._unregister_class(key)
        assert not self.registry.has(key)
        assert self.registry.get(key) is None

    def test_get_by_default_slot_main(self):
        self.registry._register_class(_TestEditor, library_identity=_FAKE_LIBRARY_IDENTITY)
        self.registry._register_class(_TestLeftEditor, library_identity=_FAKE_LIBRARY_IDENTITY)
        main = self.registry.get_by_default_slot("edit")
        left = self.registry.get_by_default_slot("action")
        assert _TestEditor.class_identity.registry_key in main
        assert _TestEditor.class_identity.registry_key not in left
        assert _TestLeftEditor.class_identity.registry_key in left

    def test_class_filter_accepts_decorated_subclass(self):
        assert self.registry._class_filter(_TestEditor) is True

    def test_class_filter_rejects_base_class_itself(self):
        assert self.registry._class_filter(BaseEditor) is False

    def test_class_filter_rejects_undecorated_subclass(self):
        assert self.registry._class_filter(_NotDecoratedEditor) is False


# ---------------------------------------------------------------------------
# OpenBehavior / opens kwarg tests
# ---------------------------------------------------------------------------


class TestOpenBehavior:
    def test_opens_accepts_string(self):
        @editor(registry_id="op_str", default_slot=SlotName.EDIT, opens="on_payload")
        class _OpensStrEditor(BaseEditor):
            def draw(self, context, container):
                pass

        assert _OpensStrEditor.class_identity.opens is OpenBehavior.ON_PAYLOAD

    def test_opens_rejects_typo(self):
        with pytest.raises(ValueError, match="not a valid OpenBehavior"):

            @editor(registry_id="op_bad", default_slot=SlotName.EDIT, opens="per_documnt")
            class _OpensTypoEditor(BaseEditor):
                def draw(self, context, container):
                    pass


# ---------------------------------------------------------------------------
# Per-key event subscriber tests
# ---------------------------------------------------------------------------


class _PlainCls:
    pass


class TestPerKeyEventSubscribers:
    def test_per_key_subscriber_receives_event_for_its_key(self):
        reg = EditorRegistry()
        received: list[LifeCycleEvent] = []
        reg.add_event_subscriber("a:editor:1", lambda evt: received.append(evt))

        reg._lifecycle_event_queue.append(
            LifeCycleEvent(
                event_type=LifeCycleEventType.CLASS_RELOADED,
                registry_key="a:editor:1",
                affected_class=_PlainCls,
                library_identity=_FAKE_LIBRARY_IDENTITY,
            )
        )
        reg._notify_batch_event_subscribers()

        assert len(received) == 1
        assert received[0].registry_key == "a:editor:1"

    def test_remove_event_subscriber_stops_callbacks(self):
        reg = EditorRegistry()
        received: list[LifeCycleEvent] = []

        def cb(evt: LifeCycleEvent) -> None:
            received.append(evt)

        reg.add_event_subscriber("a:editor:1", cb)
        reg.remove_event_subscriber("a:editor:1", cb)

        reg._lifecycle_event_queue.append(
            LifeCycleEvent(
                event_type=LifeCycleEventType.CLASS_RELOADED,
                registry_key="a:editor:1",
                affected_class=_PlainCls,
                library_identity=_FAKE_LIBRARY_IDENTITY,
            )
        )
        reg._notify_batch_event_subscribers()

        assert received == []

    def test_per_key_subscriber_exception_does_not_block_other_callbacks(self):
        """A throwing callback must not prevent later callbacks from firing."""
        reg = EditorRegistry()
        received: list[str] = []

        def throwing_cb(evt):
            raise RuntimeError("boom")

        def recording_cb(evt):
            received.append(evt.registry_key)

        reg.add_event_subscriber("a:editor:1", throwing_cb)
        reg.add_event_subscriber("a:editor:1", recording_cb)

        reg._lifecycle_event_queue.append(
            LifeCycleEvent(
                event_type=LifeCycleEventType.CLASS_RELOADED,
                registry_key="a:editor:1",
                affected_class=_PlainCls,
                library_identity=_FAKE_LIBRARY_IDENTITY,
            )
        )
        # Must not raise — exception should be swallowed and logged
        reg._notify_batch_event_subscribers()

        # The recording callback should still have fired
        assert received == ["a:editor:1"]
