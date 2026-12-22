from __future__ import annotations

import logging
import uuid
from abc import ABC, abstractmethod
from collections.abc import Callable
from contextlib import nullcontext
from typing import TYPE_CHECKING, Any, ClassVar, Literal

from nicegui import ui

from haywire.core.access import required_tier
from haywire.core.registry.lifecycle_event import LifeCycleEvent, LifeCycleEventType
from haywire.ui.editor.identity import SlotName
from haywire.ui.editor.registry import EditorRegistry
from haywire.ui.editor.wrapper import EditorWrapper

if TYPE_CHECKING:
    from haywire.core.session.session import Session
    from haywire.core.signals import RevealSignal
    from haywire.ui.editor.base import BaseEditor

logger = logging.getLogger(__name__)


class Slot(ABC):
    """Runtime manager for shell slots.

    Owns its editor wrappers, the currently active wrapper, its area
    container, and the slot's visibility state. Provides the switch,
    reveal, and poll/draw entry points used by the AppShell.
    """

    def __init__(
        self,
        session: Session,
        name: SlotName,
        registry: EditorRegistry,
        on_visibility_change: Callable[[bool], object] | None = None,
        bar_place: Literal["left", "right", "top", "bottom"] = "left",
        foldable: bool = False,
        visible: bool = True,
        size: int = 300,
    ):
        """Initialize the slot.

        Args:
            session: The owning session.
            name: Slot identifier — a :class:`SlotName`
                (ACTION, CONTEXT, EDIT, INFO, ASIDE).
            registry: Editor type registry; passed through to wrappers
                constructed via add_binding / populate_from_snapshot.
            on_visibility_change: Optional callback fired when the slot's
                visibility changes.
            bar_place: Where the bar renders relative to the area.
                ``"left"``/``"right"`` for icon slots (horizontal layout);
                ``"top"``/``"bottom"`` for tab slots (vertical layout).
            foldable: For a vertical slot, re-clicking the active tab folds the
                area and any tab click unfolds it (see
                :meth:`_on_bar_item_clicked`), and the content box uses a fixed
                pixel size; when ``False`` it fills remaining space with
                ``flex: 1``.
            visible: Initial visibility of the slot's area container.
            size: Initial pixel size for the slot's content box (width for
                horizontal slots, height for vertical foldable slots).

        After construction, callers must populate the slot via
        :meth:`populate_from_snapshot` or :meth:`add_binding` before any
        rendering. The slot is empty (no wrappers, no active wrapper) until
        populated.
        """
        self._session = session
        self.name = name
        self._registry: EditorRegistry = registry
        self._bindings: list[EditorWrapper] = []
        self._active: EditorWrapper | None = None
        self._visible: bool = visible
        self._size: int = size
        self._area_panel_container: ui.tab_panels | None = None
        self._area_parent_box: ui.element | None = None
        self._panels: dict[str, ui.element] = {}
        # binding_id -> tab-panel name. Independent of the binding id: the client caches a
        # panel by name, so a re-payload must not rename it (a new name mounts a fresh
        # canvas, and the editor's ref then points at the old detached instance).
        self._panel_names: dict[str, str] = {}
        self._drawn: set[str] = set()
        self._on_visibility_change = on_visibility_change
        self._bar_place = bar_place
        self._foldable = foldable
        self._bar_container: ui.element | None = None
        self._tab_client: Any = None
        self._registry.add_batch_event_subscriber(self._on_lifecycle_events)

    _ORIENTATION: ClassVar[Literal["horizontal", "vertical"]]

    # Whether a reveal into a collapsed slot should auto-expand it, so a revealed
    # editor is visible. Icon slots set this True; a foldable slot expands
    # regardless. See :meth:`reveal`.
    _expands_on_reveal: ClassVar[bool] = False

    @property
    def _is_horizontal(self) -> bool:
        return self._ORIENTATION == "horizontal"

    # ------------------------------------------------------------------
    # Serialising / Deserialising Slots
    # ------------------------------------------------------------------

    def to_snapshot(self) -> dict:
        """Serialize current slot state to a plain dict for persistence.

        REQUIRED editors are excluded — they are always re-injected from the
        registry at construction and don't need persisting.

        Editors whose binding has no file behind it (``state.is_unsaved``)
        are excluded too: there is nothing on disk to reopen, so persisting
        the binding only produces a dead entry that next launch skips.
        """
        from haywire.ui.editor.identity import OpenBehavior

        editors = []
        for wrapper in self._bindings:
            if wrapper.editor_cls is None:
                # Wrapper has no class loaded (registry miss); skip persisting.
                continue
            opens = getattr(wrapper.editor_cls.class_identity, "opens", OpenBehavior.REQUIRED)
            if opens is OpenBehavior.REQUIRED:
                continue
            if wrapper.state is not None and wrapper.state.is_unsaved:
                continue
            entry: dict = {"key": wrapper.editor_key}
            if wrapper._binding_id is not None:
                entry["binding_id"] = wrapper._binding_id
            label = wrapper.label or getattr(wrapper.editor_cls.class_identity, "label", wrapper.editor_key)
            entry["label"] = label
            editors.append(entry)

        return {
            "active_key": self.active_binding_id,
            "visible": self._visible,
            "size": self._size,
            "editors": editors,
        }

    def populate_from_snapshot(self, data: dict) -> None:
        """Populate the slot's wrappers from a snapshot dict.

        Injects all REQUIRED editors for this slot from the registry first,
        then appends snapshot entries (ON_PAYLOAD / ON_CONTEXT). Resolves
        the active wrapper from data["active_key"]. Unknown editor keys
        in the snapshot are skipped with a log warning.

        Idempotent only on a fresh slot — call exactly once after __init__,
        before any rendering.
        """
        from haywire.ui.editor.identity import OpenBehavior

        # REQUIRED editors are always re-injected from the registry.
        # No label set — bar resolves dynamically from class_identity.
        for key, editor_cls in self._registry.get_by_default_slot(self.name).items():
            opens = getattr(editor_cls.class_identity, "opens", OpenBehavior.REQUIRED)
            if opens is OpenBehavior.REQUIRED:
                self.add_binding(
                    editor_key=key,
                    editor_cls=editor_cls,
                    binding_id=None,
                    activate=False,
                )

        # Snapshot entries — custom labels (e.g. graph filenames) are
        # restored via direct field assignment on the returned wrapper.
        for entry in data.get("editors", []):
            key = entry.get("key")
            if not key:
                continue
            snapshot_cls = self._registry.get_by_key(key)
            if snapshot_cls is None:
                logger.warning(f"Slot '{self.name}': snapshot editor '{key}' not in registry — skipping")
                continue
            wrapper = self.add_binding(
                editor_key=key,
                editor_cls=snapshot_cls,
                binding_id=entry.get("binding_id"),
                activate=False,
            )
            if wrapper is None:
                continue
            snapshot_label = entry.get("label", "")
            if snapshot_label:
                wrapper.label = snapshot_label

        # Apply visibility/size from snapshot if present
        if "visible" in data:
            self._visible = bool(data["visible"])
        if "size" in data:
            self._size = int(data["size"])

        # Resolve initial active wrapper
        active_key = data.get("active_key")
        if active_key is not None:
            key, binding_id = EditorWrapper.split_id(active_key)
            match = self.find_binding(key, binding_id)
            if match is not None:
                self._active = match
                return
            # A stale wire string (e.g. a registry-key prefix that changed
            # between releases) otherwise silently demotes the slot to its
            # first binding — the wrong editor comes up with no clue why.
            logger.warning(
                f"Slot '{self.name}': snapshot active_key '{active_key}' matches no binding — "
                "falling back to the first one."
            )
        if self._bindings:
            self._active = self._bindings[0]

    # ------------------------------------------------------------------
    # Construction helpers
    # ------------------------------------------------------------------

    def _create_content_box(self) -> ui.element:
        """Create the slot's outer content box.

        Size axis and flex behaviour are derived from ``_ORIENTATION`` and
        ``foldable``:
        * horizontal + fold  → fixed ``width`` from ``self._size`` (default 300)
        * vertical   + fold  → fixed ``height`` from ``self._size`` (default 200)
        * vertical   no fold → ``flex: 1`` (fills remaining vertical space)

        A border is added on the bar side for horizontal slots.
        """
        if self._is_horizontal:
            border = f"border-{self._bar_place}: 1px solid var(--hw-border);"
            col = (
                ui.column()
                .classes("gap-0")
                .style(
                    f"width: {self._size}px; min-width: 150px; height: 100%; "
                    f"overflow: hidden; background: var(--hw-bg-page); {border}"
                )
            )
        elif self._foldable:
            col = (
                ui.column()
                .classes("gap-0")
                .style(f"height: {self._size}px; min-height: 0; width: 100%; overflow: hidden;")
            )
        else:
            col = ui.column().classes("gap-0 w-full").style("flex: 1; min-height: 0; overflow: hidden;")

        col._props["id"] = f"hw-slot-{self.name}"
        return col

    # ------------------------------------------------------------------
    # Queries
    # ------------------------------------------------------------------

    @property
    def active_binding(self) -> EditorWrapper | None:
        """The wrapper currently shown in the area, or ``None`` if empty."""
        return self._active

    @property
    def active_key(self) -> str | None:
        """Registry key of the active wrapper, or ``None`` if empty."""
        return self._active.editor_key if self._active is not None else None

    @property
    def active_binding_id(self) -> str | None:
        """Full wrapper id (``editor_key`` or ``editor_key::binding_id``) of the active wrapper."""
        return self._active.editor_binding_id if self._active is not None else None

    @property
    def visible(self) -> bool:
        """Whether the area container is currently visible."""
        return self._visible

    @property
    def bindings(self) -> list[EditorWrapper]:
        """Read-only view of the wrappers list."""
        return list(self._bindings)

    def _editor_accessible(self, editor_cls) -> bool:
        """Whether this session's principal may see ``editor_cls``.

        Reads the tier live on every call, so a demotion takes effect on the
        next redraw with no eviction and no re-login. The missing-identity
        fallback lives in ``required_tier`` (Slice 1), shared with the panel
        and Farmhand gates.
        """
        return bool(self._session.context.can_access(required_tier(editor_cls)))

    def _accessible_bindings(self) -> list[EditorWrapper]:
        """The bindings this principal may see, in order.

        The one place the access rule is written for editors. Bar rendering and
        panel creation both read through here, so there is a single definition
        to change rather than one conditional per call site.
        """
        return [
            wrapper
            for wrapper in self._bindings
            if wrapper.editor_cls is not None and self._editor_accessible(wrapper.editor_cls)
        ]

    def find_binding(self, editor_key: str, binding_id: str | None = None) -> EditorWrapper | None:
        """Lookup a wrapper by ``(editor_key, binding_id)``.

        An exact match (both fields equal) always wins. When ``binding_id`` is
        ``None`` and no exact match exists, falls back to the first wrapper whose
        ``editor_key`` matches.

        Warns on ambiguous matches — a key-only lookup when duplicate wrappers exist.
        """
        exact = [b for b in self._bindings if b.editor_key == editor_key and b._binding_id == binding_id]
        if exact:
            if len(exact) > 1:
                logger.warning(
                    f"Slot '{self.name}': {len(exact)} wrappers match "
                    f"({editor_key!r}, binding_id={binding_id!r}); returning the first."
                )
            return exact[0]

        if binding_id is None:
            fuzzy = [b for b in self._bindings if b.editor_key == editor_key]
            if not fuzzy:
                return None
            if len(fuzzy) > 1:
                logger.warning(
                    f"Slot '{self.name}': {len(fuzzy)} wrappers match key '{editor_key}' "
                    "(binding_id-less lookup); returning the first. "
                    "Pass binding_id to disambiguate once multi-instance tabs land."
                )
            return fuzzy[0]
        return None

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    @abstractmethod
    def render(self, parent: ui.element) -> None:
        """Render this slot into ``parent``."""
        pass

    def _render_bar_row(self) -> None:
        """Render the tab bar"""
        border_style = (
            "border-top: 1px solid var(--hw-border); border-bottom: 1px solid var(--hw-border);"
            if self._bar_place == "bottom"
            else "border-bottom: 1px solid var(--hw-border);"
        )
        self._bar_container = (
            ui.row()
            .classes("w-full items-center gap-0 flex-shrink-0 hw-slot-bar")
            .style(f"background: var(--hw-bg-surface); {border_style} min-height: 36px;")
        )
        with self._bar_container:
            self._render_bar_contents()

    def _render_bar_column(self) -> None:
        """Render the icon bar (fold toggle + per-wrapper icon buttons)."""
        border_style = (
            "border-right: 1px solid var(--hw-border);"
            if self._bar_place == "left"
            else "border-left: 1px solid var(--hw-border);"
        )
        self._bar_container = (
            ui.column()
            .classes("items-center justify-start gap-1 py-2")
            .style(
                "width: 48px; min-width: 48px; height: 100%; "
                "background: var(--hw-bg-sidebar); " + border_style + " overflow: hidden;"
            )
        )
        with self._bar_container:
            self._render_bar_contents()

    @abstractmethod
    def _render_bar_contents(self) -> None:
        pass

    @staticmethod
    def _stamp_bar_item(tab: ui.tab, wrapper: EditorWrapper) -> None:
        """Give *tab*, the bar item of *wrapper*, its test id ``slot-tab:<binding id>``.

        The key is the binding id the slot routes by, the value ``data-hw-binding`` carries on
        the editor's panel, so a scripted client (a browser test, a documentation scene) finds
        a rail icon or a tab whichever slot shows it, without relying on its wording or place.
        """
        tab.props["data-testid"] = f"slot-tab:{wrapper.editor_binding_id}"

    def _refresh_bar(self) -> None:
        """Clear + re-render the bar so tab highlight and chevron stay in sync."""
        if self._bar_container is None:
            return
        self._bar_container.clear()
        with self._bar_container:
            self._render_bar_contents()

    def _capture_tab_client(self) -> None:
        """Snapshot the current NiceGUI Client (one per browser tab).

        Called from :meth:`_render_area_contents`, which runs inside the
        ``@ui.page`` handler chain — the only moment ``ui.context.client``
        is guaranteed valid. The reference is later used by :meth:`_redraw`
        to re-enter the client's context when invoked outside any page
        handler (a hot reload, which the editor registry hands to the event
        loop), so NiceGUI calls inside an editor's ``draw()`` — including
        elements created outside a ``with container:`` block such as
        ``ui.timer`` — can find the right slot stack instead of silently
        misbehaving.
        """
        try:
            self._tab_client = ui.context.client
        except Exception as exc:
            logger.debug(f"Slot '{self.name}': could not capture client context: {exc}")
            self._tab_client = None

    def _render_area_contents(self, parent: ui.element) -> None:
        """Create the area container and draw the active wrapper's editor into its panel.

        The area container is a headless ``ui.tab_panels``, created as a child of ``parent``.

        Each wrapper gets its own ``ui.tab_panel`` keyed by ``binding_id``.
        All panels live in the DOM simultaneously; switching toggles
        visibility via ``set_value`` rather than clearing and re-rendering.

        Called once during the slot's initial render. The container and
        per-wrapper panels are stored so ``switch_to`` can change the
        active panel without rebuilding anything.
        """
        self._capture_tab_client()
        initial_value = (
            self._panel_name_for(self._active.editor_binding_id) if self._active is not None else None
        )
        with parent:
            self._area_panel_container = (
                ui.tab_panels(value=initial_value, animated=False)
                .props("keep-alive")
                .classes("hw-panel")
                .style(
                    "width: 100%; height: 100%; background: var(--hw-bg-page); color: var(--hw-text-body);"
                )
            )
        self._area_panel_container.set_visibility(self._visible)

        for wrapper in self._accessible_bindings():
            self._create_panel(wrapper)

        if self._active is None and self._area_panel_container is not None:
            with self._area_panel_container:
                ui.label("No editor").classes("hw-text-muted p-4")
        elif self._active is not None:
            # Reset _active so _activate sees the correct transition
            # semantics (not-active → active) and fires on_focus.
            initial = self._active
            self._active = None
            self._activate(initial)

    def _panel_name_for(self, binding_id: str) -> str:
        """The stable tab-panel name for ``binding_id`` (minted on first use)."""
        name = self._panel_names.get(binding_id)
        if name is None:
            name = uuid.uuid4().hex
            self._panel_names[binding_id] = name
        return name

    def _create_panel(self, wrapper: EditorWrapper) -> None:
        """Create a ``ui.tab_panel`` shell for ``wrapper``. Draw is deferred."""
        if self._area_panel_container is None:
            return
        with self._area_panel_container:
            panel = ui.tab_panel(self._panel_name_for(wrapper.editor_binding_id)).style(
                "width: 100%; height: 100%; padding: 0;"
            )
        # Direct _props writes: binding ids can hold quotes, which a .props() string would parse.
        panel._props["data-hw-binding"] = wrapper.editor_binding_id
        panel._props["data-hw-editor"] = wrapper.editor_key
        self._panels[wrapper.editor_binding_id] = panel

    def _ensure_drawn(self, wrapper: EditorWrapper) -> None:
        """Trigger first-time draw of the wrapper's panel."""
        bid = wrapper.editor_binding_id
        if bid in self._drawn:
            return
        panel = self._panels.get(bid)
        if panel is None:
            return
        wrapper.draw(panel)
        self._drawn.add(bid)

    def _redraw(self, wrapper: EditorWrapper) -> None:
        """Full redraw of one wrapper's panel and the bar.

        ``wrapper.draw(panel)`` owns the clear — it calls ``panel.clear()``
        internally and handles dead-client RuntimeErrors. The slot resets
        the drawn-set so draw() runs unconditionally, then calls
        ``panel.update()`` to push the new DOM over the live websocket
        (without it the new content stays invisible until browser refresh
        — matters chiefly for hot-reload), and ``_refresh_bar()`` so any
        bar element derived from the editor class (label, icon, can_close
        policy) re-renders with the new class.

        Runs on the event loop: the editor registry delivers a hot reload
        there. Enters the captured tab client's context first, since a hot
        reload arrives outside any page handler, so NiceGUI element/timer
        creation inside the editor's draw() can find a valid slot stack.
        See :meth:`_capture_tab_client`.
        """
        bid = wrapper.editor_binding_id
        panel = self._panels.get(bid)
        if panel is None:
            return
        client_ctx = self._tab_client if self._tab_client is not None else nullcontext()
        with client_ctx:
            self._drawn.discard(bid)
            wrapper.draw(panel)
            self._drawn.add(bid)
            try:
                panel.update()
            except Exception as exc:
                logger.debug(f"Slot '{self.name}': panel.update() raised (dead client?): {exc}")
            self._refresh_bar()

    def _activate(self, wrapper: EditorWrapper) -> None:
        """Make ``wrapper`` the active one and run its on_focus hook."""
        if self._active is not None and self._active is not wrapper:
            self._active.on_blur()
        self._active = wrapper
        wrapper.on_focus()
        self._ensure_drawn(wrapper)
        if self._area_panel_container is not None:
            self._area_panel_container.set_value(self._panel_name_for(wrapper.editor_binding_id))

    # ------------------------------------------------------------------
    # Switching
    # ------------------------------------------------------------------

    def switch_to(self, editor_key: str, binding_id: str | None = None) -> bool:
        """Change the active wrapper to the one matching ``(editor_key, binding_id)``.

        Re-renders the area on success. No-op if the target is already
        active. Logs a warning and returns ``False`` when no wrapper matches.

        Returns:
            ``True`` iff the active wrapper actually changed.
        """
        target = self.find_binding(editor_key, binding_id)
        if target is None:
            logger.warning(
                f"Slot '{self.name}': switch_to({editor_key!r}, "
                f"binding_id={binding_id!r}) — no matching wrapper"
            )
            return False

        if self._active is target:
            return False

        logger.info(f"Slot '{self.name}': switched to '{target.editor_binding_id}'")
        self._activate(target)
        return True

    def _on_bar_item_clicked(self, tab_id: str) -> None:
        """Switch to, fold, or unfold on a click of the bar item ``tab_id``.

        * Slot **folded** → unfold; if the clicked item isn't the active one,
          switch to it first. (Any item re-opens the slot.)
        * Slot **unfolded** and the clicked item **is** the active one →
          fold the slot.
        * Slot **unfolded** and a **different** item clicked → switch to it,
          staying open.

        Must be the bar's only click driver: a ``ui.tabs`` ``on_change`` runs
        ``switch_to`` before the click arrives, so a plain cross-tab click
        would then read as a re-click of the active item and fold the slot.
        """
        key, binding_id = EditorWrapper.split_id(tab_id)

        if not self._visible:
            if self.active_binding_id != tab_id:
                self.switch_to(key, binding_id)
            self.set_visible(True)
            self._refresh_bar()
            return

        if self.active_binding_id == tab_id:
            self.set_visible(False)
            return

        self.switch_to(key, binding_id)
        self._refresh_bar()

    def reveal(self, command: RevealSignal, editor_cls: type[BaseEditor] | None = None) -> bool:
        """Find-or-add the wrapper for ``command`` and activate it.

        Single entry point used by the shell's reveal dispatcher — works the
        same in every slot type (icon or tab). If the wrapper exists, switches
        to it; otherwise constructs one via :meth:`add_binding` and activates
        it. Refreshes the bar so the new/active tab is reflected.

        ``editor_cls`` names the editor for a bare :class:`RevealSignal`, which
        carries none; omit it for a :class:`Reveal`, which does.

        When :attr:`_expands_on_reveal` is set (icon slots) or the slot is
        ``foldable``, a reveal into a currently-collapsed slot also re-opens it via :meth:`set_visible` so
        the user sees the editor they triggered — even when that editor was
        already the active one behind a collapsed bar.

        Returns ``True`` iff the active wrapper actually changed *or* the slot
        was expanded as a result of the reveal.
        """
        # A bare RevealSignal names no editor — the shell resolved it from
        # @reveal_on and passes the class in. Reveal carries its own.
        if editor_cls is None:
            from haywire.core.signals import Reveal

            if not isinstance(command, Reveal):
                logger.warning(
                    f"Slot '{self.name}': reveal of {type(command).__name__} names no editor "
                    "and none was supplied, skipping"
                )
                return False
            editor_cls = command.editor
        editor_key = editor_cls.class_identity.registry_key
        binding_id = command.binding_id

        expanded = self._expand_for_reveal()

        existing = self.find_binding(editor_key, binding_id)
        if existing is not None:
            if self._active is existing:
                # Already active; the only observable change is the expand.
                return expanded
            self.switch_to(editor_key, binding_id)
            self._refresh_bar()
            return True

        wrapper = self.add_binding(
            editor_key=editor_key,
            editor_cls=editor_cls,
            binding_id=binding_id,
            activate=True,
        )
        if wrapper is None:
            # Above this principal's access tier — nothing to reveal.
            return False
        # Empty label falls through to dynamic class_identity.label
        # resolution in the bar — keeps hot-reload label updates working.
        if command.label:
            wrapper.label = command.label
        self._refresh_bar()
        return True

    def _expand_for_reveal(self) -> bool:
        """Re-open a collapsed slot ahead of a reveal, if this slot opts in.

        Returns ``True`` iff the slot was collapsed and has now been expanded.
        No-op (returns ``False``) for slots that are neither
        ``_expands_on_reveal`` nor ``foldable``, or that are already visible.
        """
        if (self._expands_on_reveal or self._foldable) and not self._visible:
            self.set_visible(True)
            return True
        return False

    def close_binding(self, wrapper: EditorWrapper) -> bool:
        """Close one wrapper — removes it and promotes a sibling if active.

        Works in any slot type (icon or tab). The bar is refreshed so the
        active highlight stays in sync. Returns ``True`` iff the wrapper
        existed and was removed.
        """
        removed = self.remove_binding(wrapper.editor_key, wrapper._binding_id)
        if removed is None:
            return False
        self._refresh_bar()
        return True

    def repayload(
        self,
        wrapper: EditorWrapper,
        new_payload: str | None,
        new_label: str | None = None,
    ) -> bool:
        """Re-key ``wrapper``'s disambiguator in place (e.g. Save-As).

        Preserves the editor instance. Works in any slot type. The slot's
        ``repayload_binding`` does collision detection and DOM-side
        housekeeping; this method adds label-update and bar-refresh.
        """
        if not self.repayload_binding(wrapper.editor_key, wrapper._binding_id, new_payload):
            return False
        if new_label is not None:
            wrapper.label = new_label
        self._refresh_bar()
        return True

    def close_tabs_for(self, binding_id: str) -> int:
        """Close every wrapper whose disambiguator == ``binding_id``.

        Refreshes the bar after each removal. Returns the count closed.
        Works in any slot type (icon or tab); the per-slot ``remove_binding``
        implementation handles wrapper cleanup and sibling promotion.
        """
        matches = [w for w in self._bindings if w._binding_id == binding_id]
        closed = 0
        for wrapper in matches:
            if self.remove_binding(wrapper.editor_key, wrapper._binding_id) is not None:
                closed += 1
        if closed:
            self._refresh_bar()
        return closed

    def add_binding(
        self,
        editor_key: str,
        editor_cls: type[BaseEditor],
        binding_id: str | None = None,
        activate: bool = False,
    ) -> EditorWrapper | None:
        """Construct a wrapper, attach the redraw callback, and add it.

        Single wrapper-construction path — used by both populate_from_snapshot
        and reveal(). Creates the panel if the area has been rendered.
        Activates the new wrapper if requested.

        The wrapper's ``label`` defaults to empty so the bar resolves it
        dynamically from ``editor_cls.class_identity.label``. Callers with
        a custom label (e.g. graph filename) assign ``wrapper.label = ...``
        on the returned wrapper.

        Returns the newly-constructed wrapper, or ``None`` when ``editor_cls``
        is above this principal's access tier. A refused binding never enters
        ``_bindings``, so ``to_snapshot`` cannot persist it into the project's
        ``workspace_state.json``, which every principal shares, and ``reveal``
        cannot activate it through ``find_binding``.
        """
        if not self._editor_accessible(editor_cls):
            logger.info(
                "Slot '%s': refusing binding for %s — above this principal's access tier",
                self.name,
                getattr(editor_cls, "__name__", editor_cls),
            )
            return None

        wrapper = EditorWrapper(
            editor_key=editor_key,
            editor_cls=editor_cls,
            registry=self._registry,
            session=self._session,
            binding_id=binding_id,
            slot=self,
        )
        wrapper.set_redraw_callback(lambda w: self._redraw(w))
        self._bindings.append(wrapper)
        if self._area_panel_container is not None:
            self._create_panel(wrapper)
        if activate:
            if self._active is None:
                self._activate(wrapper)
            else:
                self.switch_to(wrapper.editor_key, wrapper._binding_id)
        return wrapper

    def _reorder_required_binding(self, wrapper: EditorWrapper) -> None:
        """Move a just-appended REQUIRED wrapper to its ``order`` position.

        ``add_binding`` always appends, which is correct for user-opened
        ON_PAYLOAD/ON_CONTEXT tabs. For REQUIRED editors injected at runtime
        (CLASS_ADDED hot-load), the bar position must instead follow
        ``class_identity.order`` so it matches the deterministic placement
        ``populate_from_snapshot`` gets from the sorted registry. Reposition
        ``wrapper`` (currently last in ``self._bindings``) before the first
        REQUIRED binding whose ``order`` is strictly greater, keeping it
        ahead of any non-REQUIRED tabs.
        """
        from haywire.ui.editor.identity import OpenBehavior

        def order_of(w: EditorWrapper) -> int:
            return getattr(w.editor_cls.class_identity, "order", 100)

        def is_required(w: EditorWrapper) -> bool:
            opens = getattr(w.editor_cls.class_identity, "opens", OpenBehavior.REQUIRED)
            return opens is OpenBehavior.REQUIRED

        new_order = order_of(wrapper)
        insert_at = None
        for i, existing in enumerate(self._bindings):
            if existing is wrapper:
                continue
            if not is_required(existing):
                # First non-REQUIRED tab marks the end of the REQUIRED block;
                # insert here at the latest so REQUIRED stays ahead of tabs.
                insert_at = i
                break
            if order_of(existing) > new_order:
                insert_at = i
                break

        if insert_at is None:
            # Already belongs at the end of the REQUIRED block (append is fine).
            return

        self._bindings.remove(wrapper)
        self._bindings.insert(insert_at, wrapper)

    # ------------------------------------------------------------------
    # Visibility
    # ------------------------------------------------------------------

    def set_visible(self, visible: bool) -> None:
        """Show or hide the area container. Idempotent.

        Fires :attr:`on_visibility_change` only on actual state transitions so
        subscribers (e.g. the shell's divider + toggle button) aren't
        thrashed by no-op calls.
        """
        if visible == self._visible:
            return
        self._visible = visible
        if self._area_parent_box is not None:
            self._area_parent_box.set_visibility(visible)
        if self._area_panel_container is not None:
            self._area_panel_container.set_visibility(visible)
        if self._on_visibility_change is not None:
            self._on_visibility_change(visible)
        self._refresh_bar()

    def set_size(self, size_px: int) -> None:
        """Store the drag-resize result in ``self._size`` and in the style of the box it sizes.

        The browser has sized the box already. The server's style follows it, so the
        next update of the box (folding the slot and opening it again) sends the
        dragged size, not the first one: since NiceGUI 4.2 an update writes every
        style key again (.insights/feedback_nicegui42_style_reapplied.md).
        """
        self._size = int(size_px)
        box, size_property = self._sized_box()
        if box is not None:
            box.style(f"{size_property}: {self._size}px")

    def _sized_box(self) -> tuple[ui.element | None, str]:
        """The box the drag-resize sizes, and the style property it sets on it."""
        return self._area_parent_box, "width" if self._is_horizontal else "height"

    # ------------------------------------------------------------------
    # Mutation methods
    # ------------------------------------------------------------------

    def remove_binding(
        self,
        editor_key: str,
        binding_id: str | None = None,
    ) -> EditorWrapper | None:
        """Remove a single wrapper matching (editor_key, binding_id).

        Calls wrapper.cleanup() which unsubscribes from the registry and
        tears down the editor instance.
        """
        target = self.find_binding(editor_key, binding_id)
        if target is None:
            return None

        target.set_redraw_callback(None)
        target.cleanup()

        panel = self._panels.pop(target.editor_binding_id, None)
        self._panel_names.pop(target.editor_binding_id, None)
        if panel is not None:
            panel.delete()
        self._drawn.discard(target.editor_binding_id)

        was_active = self._active is target
        idx = self._bindings.index(target)
        self._bindings.remove(target)

        if was_active:
            if self._bindings:
                next_idx = min(idx, len(self._bindings) - 1)
                sibling = self._bindings[next_idx]
                self._active = None
                self._activate(sibling)
            else:
                self._active = None
        return target

    def repayload_binding(
        self,
        editor_key: str,
        old_payload: str | None,
        new_payload: str | None,
    ) -> bool:
        """Re-key an existing wrapper's binding_id in place.

        Slot owns collision detection and DOM-side housekeeping; the
        wrapper just exposes its binding_id as a mutable field via repayload().
        """
        target = self.find_binding(editor_key, old_payload)
        if target is None:
            return False
        if target._binding_id == new_payload:
            return True

        new_id = f"{editor_key}::{new_payload}" if new_payload else editor_key
        if any(b is not target and b.editor_binding_id == new_id for b in self._bindings):
            logger.warning(f"Slot '{self.name}': repayload collision — '{new_id}' already exists")
            return False

        old_id = target.editor_binding_id
        # Mutate the wrapper's field directly — the public wrapper.repayload()
        # delegates back to this slot, which would cause unbounded recursion.
        target._binding_id = new_payload

        panel = self._panels.pop(old_id, None)
        if panel is not None:
            # The panel's ``name`` stays: renaming it remounts the canvas (see _panel_names).
            panel._props["data-hw-binding"] = new_id
            panel.update()
            self._panels[new_id] = panel
        if old_id in self._panel_names:
            self._panel_names[new_id] = self._panel_names.pop(old_id)
        drawn = old_id in self._drawn
        self._drawn.discard(old_id)
        if drawn:
            self._drawn.add(new_id)
        return True

    # ------------------------------------------------------------------
    # Registry batch events
    # ------------------------------------------------------------------

    def _on_lifecycle_events(self, events: list[LifeCycleEvent]) -> None:
        """React to registry lifecycle events at the slot level.

        RELOADED is handled entirely at the wrapper level (class swap +
        redraw callback) — the slot doesn't act on it.
        """
        from haywire.ui.editor.identity import OpenBehavior

        bar_dirty = False

        for event in events:
            event_type = event.event_type

            if event_type == LifeCycleEventType.CLASS_ADDED:
                cls = event.affected_class
                if cls is None:
                    continue
                if getattr(cls.class_identity, "default_slot", None) != self.name:
                    continue
                opens = getattr(cls.class_identity, "opens", OpenBehavior.REQUIRED)
                if opens is not OpenBehavior.REQUIRED:
                    continue
                if self.find_binding(event.registry_key) is not None:
                    continue
                wrapper = self.add_binding(editor_key=event.registry_key, editor_cls=cls)
                if wrapper is None:
                    continue
                self._reorder_required_binding(wrapper)
                bar_dirty = True

            elif event_type == LifeCycleEventType.CLASS_REMOVED:
                # Iterate a snapshot of payloads since remove_binding mutates
                # self._bindings underneath us.
                payloads = [
                    wrapper._binding_id
                    for wrapper in self._bindings
                    if wrapper.editor_key == event.registry_key
                ]
                for binding_id in payloads:
                    removed = self.remove_binding(event.registry_key, binding_id=binding_id)
                    if removed is not None:
                        bar_dirty = True
                        logger.info(
                            f"Slot '{self.name}': removed wrapper '{removed.editor_binding_id}' "
                            f"(CLASS_REMOVED for '{event.registry_key}')"
                        )

        if bar_dirty:
            self._refresh_bar()

    # ------------------------------------------------------------------
    # Cleanup
    # ------------------------------------------------------------------

    def cleanup(self) -> None:
        """Tear down all wrappers. Idempotent."""
        try:
            self._registry.remove_batch_event_subscriber(self._on_lifecycle_events)
        except Exception as exc:
            logger.warning(f"Slot '{self.name}': failed to unsubscribe lifecycle listener: {exc}")
        for wrapper in list(self._bindings):
            wrapper.set_redraw_callback(None)
            wrapper.cleanup()
        self._bindings.clear()
        self._active = None
