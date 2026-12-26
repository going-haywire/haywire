"""ComponentSourceEditor — source code of the currently selected component.

Right-slot editor that mirrors ``context.active_component`` (a registry_key
string).  Works for any component type managed by a BaseRegistry subclass
(nodes, types, adapters, skins, widgets, editors, panels, settings, themes).

Editing model:

* On first keystroke the editor "pins" itself: subsequent
  ``active_component`` changes are ignored so the buffer is not blown
  away under the user's fingers.  Save and Discard both unpin.
* While pinned the editor subscribes to ``add_batch_event_subscriber`` on
  the resolved registry.  If the on-disk file changes and the new content
  differs from ``_original`` we surface a "file changed externally" banner
  with Reload-from-disk / Save-anyway actions; until one is chosen, Save
  (the key and the header button) does not write.  When the change is just
  our own save echoing back (disk == _original) we ignore it.
"""

from __future__ import annotations

import inspect
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from nicegui import core, ui

from haywire.api.workbench import (
    AccessTier,
    BaseEditor,
    RevealComponentSource,
    RevealSource,
    Save,
    SessionContext,
    Signal,
    SlotName,
    editor,
    hui,
    react_on,
    redraw_on,
    reveal_on,
)
from haywire.core.library.utils import get_registry_id_from_key

if TYPE_CHECKING:
    from nicegui.element import Element

    from haywire.core.registry.base import BaseRegistry
    from haywire.core.registry.lifecycle_event import LifeCycleEvent


logger = logging.getLogger(__name__)


def _component_path(component: object) -> Path | None:
    """The file behind a registered component, or ``None``.

    A class registry hands back a class, whose file ``inspect`` finds. A
    **document** registry hands back a parsed instance that carries its own
    ``path`` — and ``inspect.getfile`` raises ``TypeError`` on it, which would
    open the editor on nothing.
    """
    own_path = getattr(component, "path", None)
    if isinstance(own_path, Path):
        return own_path

    try:
        return Path(inspect.getfile(component))  # type: ignore[arg-type]
    except (TypeError, OSError):
        return None


@editor(
    label="Component Source",
    icon=hui.icon.node_source,
    default_slot=SlotName.CONTEXT,
    description="Source code of the currently selected component.",
    requires=AccessTier.ADMIN,
)
class ComponentSourceEditor(BaseEditor):
    """Source viewer/editor that follows ``context.active_component``.

    Needs ``admin``, as the file editors do: ``edit`` changes graphs, not the project's code
    (docs/guides/security.md §9).
    """

    def __init__(self, wrapper) -> None:
        super().__init__(wrapper)
        # Buffer state
        self._content: str = ""
        self._original: str = ""
        self._pinned: bool = False
        self._conflict: bool = False

        # Resolved target (refreshed on every draw when not pinned)
        self._cls: type | None = None
        self._path: Path | None = None
        self._registry_key: str | None = None
        self._is_editable: bool = False

        # UI handles (nullable; reset in cleanup)
        self._editor: ui.codemirror | None = None
        self._save_button: ui.button | None = None
        self._path_line: hui.FittedPath | None = None
        self._readonly_badge: ui.element | None = None
        self._pin_banner: ui.element | None = None
        self._conflict_banner: ui.element | None = None

        # Lifecycle subscription bookkeeping
        self._subscribed_registry: BaseRegistry | None = None
        self._subscribed_key: str | None = None

    # ------------------------------------------------------------------
    # Event-bus subscriptions
    # ------------------------------------------------------------------

    @redraw_on(SessionContext.active_component)
    def _redraw_on_active_component(self, context: SessionContext, event: Signal) -> None:
        if self._pinned:
            return
        self.wrapper.redraw()

    @redraw_on(SessionContext.active_workbench_theme_key)
    def _redraw_on_theme(self, context: SessionContext, event: Signal) -> None:
        pass

    @reveal_on(RevealComponentSource)
    @classmethod
    def _on_reveal_component_source(cls, context: SessionContext, event: RevealComponentSource) -> bool:
        """Answer core's "show me this component's code".

        Core can name a registry key but not an editor class — naming this one
        would mean core importing a barn library, the dependency arrow
        backwards. So it publishes a key and the library owning the viewer
        (this one) claims it via ``@reveal_on``.

        Points ``active_component`` at the key and lets the framework do the
        reveal. The write must happen HERE, before the reveal: this editor
        renders from ``active_component``, so a reveal that ran first would
        show the previous component until the redraw caught up.
        """
        context.active_component = event.registry_key
        return True

    # ------------------------------------------------------------------
    # BaseEditor interface
    # ------------------------------------------------------------------

    def draw(self, context: SessionContext, container: Element) -> None:
        if not self._pinned:
            self._resolve_target(context)
            self._read_buffer()
            self._conflict = False

        with container:
            self._render(context)

    def cleanup(self) -> None:
        self._unsubscribe_lifecycle()
        self._editor = None
        self._save_button = None
        self._path_line = None
        self._readonly_badge = None
        self._pin_banner = None
        self._conflict_banner = None

    # ------------------------------------------------------------------
    # Target resolution
    # ------------------------------------------------------------------

    def _resolve_target(self, context: SessionContext) -> None:
        registry_key = context.active_component
        if not registry_key:
            self._cls = None
            self._path = None
            self._registry_key = None
            self._is_editable = False
            self._sync_subscription(context)
            return

        self._registry_key = registry_key
        self._cls = self._lookup_class(context, registry_key)

        if self._cls is not None:
            self._path = _component_path(self._cls)
        else:
            self._path = None

        self._is_editable = self._compute_is_editable(context)
        self._sync_subscription(context)

    def _lookup_class(self, context: SessionContext, registry_key: str) -> type | None:
        app = context.app
        if app is None:
            return None
        return app.library_service.lookup_component_class(registry_key)

    def _compute_is_editable(self, context: SessionContext) -> bool:
        if not self._registry_key:
            return False
        app = context.app
        if app is None:
            return False
        lib_id = self._registry_key.split(":", 1)[0]
        install_type = app.library_service.get_library_registry().get_library_install_type(lib_id)
        return install_type is not None and install_type.is_editable()

    def _read_buffer(self) -> None:
        text = self._read_file(self._path)
        self._content = text
        self._original = text

    @staticmethod
    def _read_file(path: Path | None) -> str:
        if path is None or not path.exists():
            return ""
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    # ------------------------------------------------------------------
    # Rendering
    # ------------------------------------------------------------------

    def _render(self, context: SessionContext) -> None:
        if not context.active_component:
            hui.empty_state(
                "Select a component to view its source",
                icon=hui.icon.node_source,
            )
            return
        if self._cls is None or self._path is None:
            class_name = get_registry_id_from_key(context.active_component)
            hui.empty_state(
                f"No source file for {class_name}",
                icon=hui.icon.empty_binary,
                hint="(dynamically generated or missing class)",
            )
            return
        if not self._path.exists():
            hui.empty_state(
                f"Source file not found: {self._path}",
                icon=hui.icon.warning,
            )
            return

        with ui.column().classes("w-full h-full gap-0"):
            self._render_header()
            self._render_pin_banner()
            self._render_conflict_banner()
            self._render_editor(context)
        self._refresh_chrome()

    def _render_header(self) -> None:
        with hui.slot_header():
            (
                ui.button(icon="arrow_back", on_click=self._open_in_code_editor)
                .props("flat dense round size=sm")
                .tooltip("Open in editor")
            )
            ui.icon(hui.icon.node_source, size="14px").classes("hw-text-dim")
            self._path_line = hui.fitted_path(self._path, text="—").classes("hw-hint font-mono flex-1")

            if not self._is_editable:
                self._readonly_badge = hui.hint("Read-only").style(
                    "padding: 1px 6px; border: 1px solid var(--hw-border); border-radius: 3px;"
                )
            else:
                self._readonly_badge = None
                self._save_button = hui.icon_action(
                    hui.icon.save, tooltip="Save", on_click=self._save, command=Save
                )

    def _render_pin_banner(self) -> None:
        with (
            ui.row()
            .classes("w-full items-center px-3 gap-2 flex-shrink-0")
            .style(
                "min-height: 26px; background: var(--hw-bg-surface);"
                " border-bottom: 1px solid var(--hw-border);"
            )
        ) as banner:
            self._pin_banner = banner
            name = self._path.name if self._path else "buffer"
            hui.hint(f"• editing {name}").classes("flex-1")
            ui.button("Discard", on_click=self._discard).props("flat dense size=sm").tooltip(
                "Drop edits and follow the current selection again"
            )
        banner.set_visibility(self._pinned)

    def _render_conflict_banner(self) -> None:
        with (
            ui.row()
            .classes("w-full items-center px-3 gap-2 flex-shrink-0")
            .style(
                "min-height: 26px; background: var(--hw-bg-warning, #5a3a00);"
                " border-bottom: 1px solid var(--hw-border);"
            )
        ) as banner:
            self._conflict_banner = banner
            ui.icon(hui.icon.warning, size="14px").classes("hw-text-dim")
            ui.label("File changed on disk").classes("text-xs flex-1")
            ui.button("Reload from disk", on_click=self._reload_from_disk).props("flat dense size=sm")
            ui.button("Save anyway", on_click=lambda: self._save(overwrite_disk_change=True)).props(
                "flat dense size=sm"
            )
        banner.set_visibility(self._conflict)

    def _render_editor(self, context: SessionContext) -> None:
        with (
            ui.element("div")
            .classes("hw-cm-isolate")
            .style("flex: 1; min-height: 0; width: 100%; display: flex;")
        ):
            on_change = self._on_text_changed if self._is_editable else None
            self._editor = ui.codemirror(
                value=self._content,
                language="Python",
                theme=self._codemirror_theme(context),
                on_change=on_change,
            ).style("flex: 1; min-height: 0; width: 100%; height: 100%;")
            self._inject_completions()

    def _inject_completions(self) -> None:
        if self._editor is None:
            return
        from haywire.ui.extends.codemirror import attach_code_intelligence

        attach_code_intelligence(
            self._editor,
            language_filter=("Python",),
            path=str(self._path) if self._path is not None else None,
        )

    @staticmethod
    def _codemirror_theme(context: SessionContext) -> Literal["vscodeLight", "vscodeDark"]:
        theme_key = context.active_workbench_theme_key or "dark"
        return "vscodeLight" if "light" in theme_key else "vscodeDark"

    # ------------------------------------------------------------------
    # Editing flow
    # ------------------------------------------------------------------

    def _on_text_changed(self, event) -> None:
        new_value = getattr(event, "value", None)
        if not isinstance(new_value, str):
            return
        self._content = new_value
        if not self._pinned and self._content != self._original:
            self._pinned = True
        self._refresh_chrome()

    @react_on(Save)
    def _on_save(self, context: SessionContext, event: Save) -> None:
        """Write the source to its file, unless it is read-only."""
        if self._is_editable:
            self._save()

    def _save(self, *, overwrite_disk_change: bool = False) -> None:
        """Write the buffer to its file; after a change on disk, only with ``overwrite_disk_change``."""
        if self._path is None:
            return
        if self._conflict and not overwrite_disk_change:
            ui.notify("File changed on disk: Reload from disk or Save anyway.", type="warning")
            return
        try:
            self._path.write_text(self._content, encoding="utf-8")
        except OSError as exc:
            ui.notify(f"Save failed: {exc}", type="negative")
            return
        self._original = self._content
        self._pinned = False
        self._conflict = False
        self._refresh_chrome()
        ui.notify(f"Saved {self._path.name}", type="positive")

    def _discard(self) -> None:
        text = self._read_file(self._path)
        self._content = text
        self._original = text
        self._pinned = False
        self._conflict = False
        if self._editor is not None:
            self._editor.value = text
        self._refresh_chrome()

    def _reload_from_disk(self) -> None:
        self._discard()

    def _open_in_code_editor(self) -> None:
        """Hand this component's file to whoever edits files.

        Publishes ``RevealSource`` rather than naming ``CodeEditor``: the claim
        rule (which extensions are editable, and pointing ``active_file`` at the
        path) belongs to that editor's ``@reveal_on`` hook, so a path it vetoes
        opens nothing instead of landing in CodeMirror.
        """
        if self._path is None:
            return
        wrapper = self.wrapper
        session = getattr(wrapper, "_session", None) if wrapper is not None else None
        if session is None:
            return

        session.publish(RevealSource(binding_id=str(self._path), label=self._path.name))

    # ------------------------------------------------------------------
    # Lifecycle subscription (external-change detection)
    #
    # Uses add_batch_event_subscriber on BaseRegistry — available on all
    # registry types.  The batch is filtered for the specific registry_key
    # this editor is currently displaying.
    # ------------------------------------------------------------------

    def _resolve_registry(self, context: SessionContext) -> BaseRegistry | None:
        """Return the BaseRegistry that owns self._registry_key, or None."""
        if not self._registry_key:
            return None
        app = context.app
        if app is None:
            return None
        try:
            return app.library_service.get_registry_for_key(self._registry_key)
        except Exception:
            return None

    def _sync_subscription(self, context: SessionContext) -> None:
        target_key = self._registry_key if self._path is not None else None
        if target_key == self._subscribed_key:
            return
        self._unsubscribe_lifecycle()
        if target_key is None:
            return
        registry = self._resolve_registry(context)
        if registry is None:
            return
        try:
            registry.add_batch_event_subscriber(self._on_lifecycle_batch)
        except Exception as exc:
            logger.debug("subscribe failed for %s: %s", target_key, exc)
            return
        self._subscribed_registry = registry
        self._subscribed_key = target_key

    def _unsubscribe_lifecycle(self) -> None:
        if self._subscribed_registry is None:
            return
        try:
            self._subscribed_registry.remove_batch_event_subscriber(self._on_lifecycle_batch)
        except Exception as exc:
            logger.debug("unsubscribe failed: %s", exc)
        self._subscribed_registry = None
        self._subscribed_key = None

    def _on_lifecycle_batch(self, events: list[LifeCycleEvent]) -> None:
        """Take the file's change from disk on the event loop; a batch arrives on any thread."""
        if self._path is None or self._subscribed_key is None:
            return
        # Only react if an event touches our watched key.
        if not any(e.matches_registry_key(self._subscribed_key) for e in events):
            return
        loop = core.loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(self._take_disk_change)
        else:
            self._take_disk_change()

    def _take_disk_change(self) -> None:
        """Show the file as it is on disk, or flag the conflict while the buffer is pinned."""
        if self._path is None or self._subscribed_key is None:
            return
        try:
            disk = self._read_file(self._path)
        except Exception:
            return
        if disk == self._original:
            return

        if not self._pinned:
            self._content = disk
            self._original = disk
            if self._editor is not None:
                self._editor.value = disk
            return

        self._original = disk
        self._conflict = True
        self._refresh_chrome()

    # ------------------------------------------------------------------
    # Chrome refresh
    # ------------------------------------------------------------------

    def _refresh_chrome(self) -> None:
        if self._pin_banner is not None:
            self._pin_banner.set_visibility(self._pinned)
        if self._conflict_banner is not None:
            self._conflict_banner.set_visibility(self._conflict)
        if self._save_button is not None:
            self._save_button.set_visibility(self._content != self._original)
