"""Tests for TabSlot — the tabbed variant for the EDIT / INFO slots."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from haywire.core.signals import Reveal
from haywire.ui.app.tab_slot import TabSlot
from haywire.ui.editor.identity import OpenBehavior, SlotName

# Stub SessionContext for tests that aren't about access control — always
# grants, so add_binding's admission gate (Slice 4) never refuses here.
_ALLOW_ALL_CONTEXT = SimpleNamespace(can_access=lambda required: True)


def _slot(*, session: Any, registry: Any, **kwargs: Any) -> TabSlot:
    """Construct a TabSlot from structural test doubles.

    ``_FakeRegistry`` / a SimpleNamespace session implement only the slice the
    slot touches; the casts keep that seam in one place.
    """
    return TabSlot(session=cast(Any, session), registry=cast(Any, registry), **kwargs)


def _render(slot: TabSlot, container: Any) -> Any:
    """Render into a ``_FakeContainer`` stand-in for a NiceGUI Element."""
    return slot.render(cast(Any, container))


def _add(slot: TabSlot, *, editor_cls: Any, **kwargs: Any) -> Any:
    """Add a binding backed by a structural fake editor class."""
    return slot.add_binding(editor_cls=cast(Any, editor_cls), **kwargs)


def _find(slot: TabSlot, *args: Any) -> Any:
    """``find_binding`` narrowed to non-None (a miss is a broken precondition)."""
    found = slot.find_binding(*args)
    assert found is not None, f"no binding for {args!r}"
    return found


class _FakeRegistry:
    """Stub EditorRegistry — provides all subscriber hooks wrappers need."""

    def __init__(self):
        self._subscribers: dict = {}

    def add_batch_event_subscriber(self, _cb) -> None:
        pass

    def remove_batch_event_subscriber(self, _cb) -> None:
        pass

    def add_event_subscriber(self, key, cb) -> None:
        self._subscribers.setdefault(key, []).append(cb)

    def remove_event_subscriber(self, key, cb) -> None:
        if key in self._subscribers:
            try:
                self._subscribers[key].remove(cb)
            except ValueError:
                pass
            if not self._subscribers[key]:
                del self._subscribers[key]


_REGISTRY = _FakeRegistry()


class _FakeProps(dict):
    """NiceGUI's ``Element.props``: the element's props as a dict, also callable as ``.props("…")``."""

    def __init__(self, element: Any) -> None:
        super().__init__()
        self._element = element

    def __call__(self, *_a: Any, **_k: Any) -> Any:
        return self._element


class _FakeContainer:
    # Tests stamp ad-hoc marker attributes on instances to record how the
    # element was constructed; __setattr__/__getattr__ are typed loosely so
    # those recordings need no per-site casts.
    def __setattr__(self, name: str, value: Any) -> None:
        object.__setattr__(self, name, value)

    def __getattr__(self, name: str) -> Any:
        raise AttributeError(name)

    def __init__(self):
        self.clear_calls = 0
        self.visible = True
        self.value = None
        self.children = []
        self._props = _FakeProps(self)
        self.handlers: dict = {}

    def clear(self):
        self.clear_calls += 1

    def set_visibility(self, v):
        self.visible = v

    def set_value(self, v):
        self.value = v

    def update(self):
        pass

    def delete(self):
        self.deleted = True

    def classes(self, *_a, **_k):
        return self

    def style(self, *_a, **_k):
        return self

    @property
    def props(self) -> _FakeProps:
        return self._props

    def tooltip(self, *_a, **_k):
        return self

    def on(self, event, handler=None, *_a, **_k):
        if handler is not None:
            self.handlers.setdefault(event, []).append(handler)
        return self

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return None


def _install_ui_fakes(monkeypatch):
    from haywire.ui.app import slot as slot_mod
    from haywire.ui.app import tab_slot as mod

    created = []

    def _factory(kind):
        def _make(*_a, **_k):
            c = _FakeContainer()
            c._kind = kind
            c._args = _a
            c._kwargs = _k
            created.append((kind, c))
            return c

        return _make

    for kind in ["row", "column", "button", "label", "icon", "separator"]:
        monkeypatch.setattr(mod.ui, kind, _factory(kind), raising=False)
    monkeypatch.setattr(mod.ui, "tabs", _factory("tabs"), raising=False)
    monkeypatch.setattr(mod.ui, "tab", _factory("tab"), raising=False)
    monkeypatch.setattr(slot_mod.ui, "tab_panels", _factory("tab_panels"))
    monkeypatch.setattr(slot_mod.ui, "tab_panel", _factory("tab_panel"))
    monkeypatch.setattr(slot_mod.ui, "label", _factory("label"))
    return created


def _editor_cls(key, opens=OpenBehavior.ON_PAYLOAD, label="Lbl"):
    return type(
        f"_E_{key}",
        (),
        {"class_identity": SimpleNamespace(registry_key=key, label=label, opens=opens)},
    )


def test_tab_slot_reveal_adds_binding_and_makes_active(monkeypatch):
    _install_ui_fakes(monkeypatch)
    cls = _editor_cls("a")
    reg = _FakeRegistry()
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.EDIT,
        registry=reg,
    )
    _render(slot, _FakeContainer())

    opened = slot.reveal(Reveal(editor=cls, binding_id="/tmp/a", label="a.graph"))
    assert opened is True
    assert slot.active_binding_id == "a::/tmp/a"
    assert _find(slot, "a", "/tmp/a") is not None


def test_tab_slot_reveal_existing_activates_no_duplicate(monkeypatch):
    _install_ui_fakes(monkeypatch)
    cls = _editor_cls("a")
    reg = _FakeRegistry()
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.EDIT,
        registry=reg,
    )
    _add(slot, editor_key="a", editor_cls=cls, binding_id="/tmp/a")
    binding = _find(slot, "a", "/tmp/a")
    slot._active = binding
    _render(slot, _FakeContainer())

    # Already the active tab: reveal returns False (no change).
    assert slot.reveal(Reveal(editor=cls, binding_id="/tmp/a", label="a")) is False
    assert len([b for b in slot.bindings if b.editor_key == "a"]) == 1


def test_tab_slot_close_binding_removes_and_promotes_sibling(monkeypatch):
    _install_ui_fakes(monkeypatch)
    cls_a = _editor_cls("a")
    cls_b = _editor_cls("b")
    reg = _FakeRegistry()
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.EDIT,
        registry=reg,
    )
    _add(slot, editor_key="a", editor_cls=cls_a, binding_id="p1")
    _add(slot, editor_key="b", editor_cls=cls_b, binding_id="p2")
    wrapper_a = _find(slot, "a", "p1")
    slot._active = wrapper_a
    _render(slot, _FakeContainer())

    assert slot.close_binding(wrapper_a) is True
    assert slot.find_binding("a", "p1") is None
    assert slot.active_binding_id == "b::p2"


def test_tab_slot_repayload_updates_ids(monkeypatch):
    _install_ui_fakes(monkeypatch)
    cls = _editor_cls("a")
    reg = _FakeRegistry()
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.EDIT,
        registry=reg,
    )
    _add(slot, editor_key="a", editor_cls=cls, binding_id="old")
    wrapper = _find(slot, "a", "old")
    slot._active = wrapper
    _render(slot, _FakeContainer())

    assert slot.repayload(wrapper, "new", new_label="new.graph") is True
    assert slot.active_binding_id == "a::new"
    assert _find(slot, "a", "new") is not None
    assert slot.find_binding("a", "old") is None


def test_tab_slot_close_tabs_for_payload_closes_matching(monkeypatch):
    _install_ui_fakes(monkeypatch)
    cls = _editor_cls("a")
    reg = _FakeRegistry()
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.EDIT,
        registry=reg,
    )
    _add(slot, editor_key="a", editor_cls=cls, binding_id="p1")
    _add(slot, editor_key="a", editor_cls=cls, binding_id="p2")
    slot._active = _find(slot, "a", "p1")
    _render(slot, _FakeContainer())

    closed = slot.close_tabs_for("p1")
    assert closed == 1
    assert slot.find_binding("a", "p1") is None
    assert _find(slot, "a", "p2") is not None


# ---------------------------------------------------------------------------
# Task 7: X-button calls wrapper.close() directly (no event)
# ---------------------------------------------------------------------------


import asyncio  # noqa: E402


def _run_async(coro):
    """Worker-thread runner for async tests — see test_editor_wrapper.py."""
    import threading

    box: list = []

    def _runner():
        loop = asyncio.new_event_loop()
        try:
            box.append(("ok", loop.run_until_complete(coro)))
        except BaseException as e:
            box.append(("err", e))
        finally:
            loop.close()

    t = threading.Thread(target=_runner)
    t.start()
    t.join()
    tag, value = box[0]
    if tag == "err":
        raise value
    return value


class _VetoEditor:
    """Editor that vetoes close based on .allow."""

    class_identity = SimpleNamespace(
        registry_key="veto:editor:1",
        label="Veto",
        default_slot=SlotName.EDIT,
        opens=OpenBehavior.ON_PAYLOAD,
    )

    def __init__(self, wrapper):
        self.wrapper = wrapper
        self.consent_calls = 0
        self.allow = True

    async def handle_close_request(self):
        self.consent_calls += 1
        return self.allow

    def draw(self, context, container):
        pass


def test_on_tab_close_clicked_calls_wrapper_close(monkeypatch):
    _install_ui_fakes(monkeypatch)
    reg = _FakeRegistry()
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.EDIT,
        registry=reg,
    )
    _add(slot, editor_key="veto:editor:1", editor_cls=_VetoEditor)
    target = _find(slot, "veto:editor:1")
    slot._active = target
    _render(slot, _FakeContainer())
    target._instantiate()
    target._instance.allow = True

    _run_async(slot._on_tab_close_clicked("veto:editor:1"))

    # Tab gone after consent allowed
    assert slot.find_binding("veto:editor:1") is None


def test_on_tab_close_clicked_respects_veto(monkeypatch):
    _install_ui_fakes(monkeypatch)
    reg = _FakeRegistry()
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.EDIT,
        registry=reg,
    )
    _add(slot, editor_key="veto:editor:1", editor_cls=_VetoEditor)
    target = _find(slot, "veto:editor:1")
    slot._active = target
    _render(slot, _FakeContainer())
    target._instantiate()
    target._instance.allow = False  # veto

    _run_async(slot._on_tab_close_clicked("veto:editor:1"))

    # Tab still there
    assert _find(slot, "veto:editor:1") is target


def test_on_tab_close_clicked_no_longer_emits_tab_close_requested(monkeypatch):
    """Regression: the X-button must NOT emit any session signal."""
    _install_ui_fakes(monkeypatch)
    cls = _editor_cls("a")
    reg = _FakeRegistry()
    signals_seen: list = []

    sess = SimpleNamespace(
        context=_ALLOW_ALL_CONTEXT,
        signal=lambda s: signals_seen.append(s),
        reveal=lambda r: None,
    )
    slot = _slot(session=sess, name=SlotName.EDIT, registry=reg)
    _add(slot, editor_key="a", editor_cls=cls)
    target = _find(slot, "a")
    slot._active = target
    _render(slot, _FakeContainer())

    _run_async(slot._on_tab_close_clicked("a"))

    # No signals emitted by the close path
    assert signals_seen == []


# ---------------------------------------------------------------------------
# Task 10: dirty badge prefix
# ---------------------------------------------------------------------------


def _dirty_icon_calls(created):
    """Slot-drawn dirty markers — `ui.icon('circle')` elements in the bar."""
    return [c for kind, c in created if kind == "icon" and c._args and c._args[0] == "circle"]


def test_dirty_wrapper_renders_slot_owned_dirty_marker(monkeypatch):
    """When state.is_dirty is True, the slot draws a 'circle' dirty marker
    around the editor's tab interior so the user sees unsaved work — and the
    label text itself is never mutated (no '• ' prefix).
    """
    created = _install_ui_fakes(monkeypatch)
    cls = _editor_cls("a", label="MyEditor")
    reg = _FakeRegistry()
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.EDIT,
        registry=reg,
    )
    _add(slot, editor_key="a", editor_cls=cls, binding_id="p1")
    target = _find(slot, "a", "p1")
    target.label = "my.graph"
    slot._active = target
    target.set_dirty(True)

    # Clear the created log and re-render the bar
    created.clear()
    slot._render_bar_contents()

    # A slot-owned 'circle' dirty marker is drawn.
    assert _dirty_icon_calls(created), "No slot-owned 'circle' dirty marker found"
    # The label text is not bullet-prefixed — the dirty signal lives in the icon.
    label_calls = [c for kind, c in created if kind == "label"]
    assert not any(c._args and c._args[0].startswith("• ") for c in label_calls)


def test_clean_wrapper_renders_no_dirty_marker(monkeypatch):
    created = _install_ui_fakes(monkeypatch)
    cls = _editor_cls("a", label="MyEditor")
    reg = _FakeRegistry()
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.EDIT,
        registry=reg,
    )
    _add(slot, editor_key="a", editor_cls=cls, binding_id="p1")
    target = _find(slot, "a", "p1")
    target.label = "my.graph"
    slot._active = target
    # is_dirty is False by default

    created.clear()
    slot._render_bar_contents()

    assert not _dirty_icon_calls(created), "Clean wrapper should draw no dirty marker"


def test_the_slot_wrapper_carries_its_name(monkeypatch):
    """The keymap listener finds a slot, and the shell CSS lights its bar, by ``data-hw-slot``."""
    created = _install_ui_fakes(monkeypatch)

    def recording_props(self, *args, **_kwargs):
        if args:
            self._props["text"] = args[0]
        return self

    monkeypatch.setattr(_FakeContainer, "props", recording_props)
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT), name=SlotName.INFO, registry=_FakeRegistry()
    )

    _render(slot, _FakeContainer())

    wrapper = created[0][1]
    assert wrapper._props.get("text") == 'data-hw-slot="info"'


def test_each_tab_carries_its_binding_id_as_test_id(monkeypatch):
    """A scripted client finds a tab by ``data-testid="slot-tab:<binding id>"`` (#379).

    The id goes in as a prop value, never through the parsed ``.props("…")`` string, so a path
    with a space or a quote stays whole.
    """
    created = _install_ui_fakes(monkeypatch)
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT), name=SlotName.EDIT, registry=_FakeRegistry()
    )
    _render(slot, _FakeContainer())
    slot.reveal(Reveal(editor=_editor_cls("a"), binding_id='/tmp/my "a".graph', label="a"))

    tab = next(
        c for (kind, c) in created if kind == "tab" and c._kwargs.get("name") == 'a::/tmp/my "a".graph'
    )
    assert tab.props["data-testid"] == 'slot-tab:a::/tmp/my "a".graph'


def _click_tab(created, binding_id):
    """Fire the per-tab 'click' handler the TabSlot wired for ``binding_id``."""
    tab = next(c for (kind, c) in created if kind == "tab" and c._kwargs.get("name") == binding_id)
    for handler in tab.handlers.get("click", []):
        handler(SimpleNamespace())


def _foldable_info_slot(monkeypatch, vis_calls):
    created = _install_ui_fakes(monkeypatch)
    slot = _slot(
        session=SimpleNamespace(context=_ALLOW_ALL_CONTEXT),
        name=SlotName.INFO,
        registry=_FakeRegistry(),
        bar_place="top",
        foldable=True,
        on_visibility_change=vis_calls.append,
    )
    _add(slot, editor_key="a", editor_cls=_editor_cls("a", opens=OpenBehavior.ON_CONTEXT))
    _add(slot, editor_key="b", editor_cls=_editor_cls("b", opens=OpenBehavior.ON_CONTEXT))
    slot._active = _find(slot, "a")
    _render(slot, _FakeContainer())
    return slot, created


def test_foldable_tab_slot_click_active_tab_folds_and_unfolds(monkeypatch):
    vis_calls: list = []
    slot, created = _foldable_info_slot(monkeypatch, vis_calls)

    _click_tab(created, "a")
    assert slot.visible is False
    _click_tab(created, "a")
    assert slot.visible is True
    assert vis_calls == [False, True]


def test_foldable_tab_slot_click_other_tab_switches_and_stays_open(monkeypatch):
    vis_calls: list = []
    slot, created = _foldable_info_slot(monkeypatch, vis_calls)

    _click_tab(created, "b")
    assert slot.active_key == "b"
    assert slot.visible is True
    assert vis_calls == []


def test_foldable_tab_slot_click_other_tab_while_folded_unfolds_and_switches(monkeypatch):
    vis_calls: list = []
    slot, created = _foldable_info_slot(monkeypatch, vis_calls)

    _click_tab(created, "a")
    _click_tab(created, "b")
    assert slot.active_key == "b"
    assert slot.visible is True


def test_foldable_tab_slot_has_no_fold_button_or_tabs_on_change(monkeypatch):
    slot, created = _foldable_info_slot(monkeypatch, [])

    assert not [c for (kind, c) in created if kind == "button" and c._kwargs.get("icon") != "close"]
    tabs = [c for (kind, c) in created if kind == "tabs"]
    assert tabs
    assert all(t._kwargs.get("on_change") is None for t in tabs)


def test_foldable_tab_slot_reveal_into_folded_slot_unfolds(monkeypatch):
    vis_calls: list = []
    slot, created = _foldable_info_slot(monkeypatch, vis_calls)
    _click_tab(created, "a")

    assert slot.reveal(Reveal(editor=_editor_cls("a", opens=OpenBehavior.ON_CONTEXT))) is True
    assert slot.visible is True
    assert vis_calls == [False, True]
