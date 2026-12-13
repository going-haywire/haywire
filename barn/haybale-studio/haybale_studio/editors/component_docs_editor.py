"""ComponentDocsEditor — shows detail info for the selected component.

Renders in the right area and follows ``SessionContext.active_component``. Below the
header come foldable panels: *Documentation* (the generated page, open), for a node or
macro *Examples* (the example graphs on this machine that place it, open), and *Identifiers* (key, class,
module, menu and usage snippets, folded).
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING

from nicegui import ui

from haybale_studio._docstring import own_docstring
from haywire.api.workbench import (
    AccessTier,
    BaseEditor,
    RevealComponentDocs,
    SelectionMoved,
    SessionContext,
    SlotName,
    editor,
    hui,
    redraw_on,
    reveal_on,
    set_hover_tip,
)
from haywire.core.library.utils import split_reg_key

if TYPE_CHECKING:
    from nicegui.element import Element


# --8<-- [start:component_docs_editor]
@editor(
    label="Component Detail",
    icon=hui.icon.library_component,
    default_slot=SlotName.CONTEXT,
    description="Detailed documentation for the selected component.",
    order=30,
    requires=AccessTier.VIEW,
)
class ComponentDocsEditor(BaseEditor):
    """Displays documentation and port information for the selected component.

    Rebuilds on ACTIVE_COMPONENT_CHANGED context events.
    """

    def __init__(self, wrapper):
        super().__init__(wrapper)
        self._container = None
        # Which panels are open, kept across components so a fold sticks while clicking through nodes.
        self._expansion: dict[str, bool] = {}
        self._menu_provider = None

    @redraw_on(
        SessionContext.active_component,
        SelectionMoved,
    )
    def _refresh_on_relevant_event(self, context: SessionContext, event) -> None:
        # Empty body — the decorator triggers wrapper.redraw() after return.
        pass

    @reveal_on(RevealComponentDocs)
    @classmethod
    def _on_reveal_component_docs(cls, context: SessionContext, event: RevealComponentDocs) -> bool:
        """Answer "show me this component's docs".

        The docs counterpart of ``ComponentSourceEditor._on_reveal_component_source``,
        and class-level for the same reason: the publisher knows a registry key
        but not an editor class, so it names none and this class claims the
        signal.

        Points ``active_component`` at the key BEFORE the reveal — this editor
        renders from ``active_component``, so a reveal that ran first would show
        the previous component until the redraw caught up.
        """
        context.active_component = event.registry_key
        return True

    def draw(self, context: SessionContext, container: Element) -> None:
        self._container = container
        self._rebuild(context)

    # --8<-- [end:component_docs_editor]

    _COMP_ICONS = {
        "nodes": hui.icon.node,
        "macros": hui.icon.macro,
        "catalogs": hui.icon.catalog,
        "widgets": hui.icon.widget,
        "types": hui.icon.type,
        "adapters": hui.icon.adapter,
        "skins": hui.icon.skin,
        "settings": hui.icon.node_settings,
        "states": hui.icon.state,
        "themes": hui.icon.theme,
        "panels": hui.icon.panel,
        "editors": hui.icon.editor,
        "farmhands": hui.icon.farmhand,
    }

    def _rebuild(self, context: SessionContext) -> None:
        if self._container is None:
            return
        registry_key = context.active_component
        with self._container:
            if not registry_key:
                with ui.column().classes("w-full h-full gap-0"):
                    with hui.slot_header("Component Detail", icon=hui.icon.library_component):
                        pass
                    hui.empty_state(
                        "Click a node or widget",
                        icon=hui.icon.library_docs,
                        hint="to view its documentation",
                    )
                return

            app = context.app
            lib_id, comp_singular, class_name = split_reg_key(registry_key)
            comp_type = f"{comp_singular}s"

            cls = app.library_service.lookup_component_class(registry_key)
            identity = getattr(cls, "class_identity", None) if cls else None

            label = getattr(identity, "label", None) or class_name or "?"
            description = getattr(identity, "description", None) or ""
            deprecation_warning = getattr(identity, "deprecation_warning", "") or ""
            tags = getattr(identity, "tags", []) or []
            icon = self._COMP_ICONS.get(comp_type, "extension")
            # A document component (a macro) is an instance: its own class
            # describes the element type, so name, module and docstring come
            # off the identity instead.
            is_class = isinstance(cls, type)
            actual_name = cls.__name__ if isinstance(cls, type) else class_name
            module_path = getattr(cls, "__module__", None) if is_class else None
            source_file = getattr(identity, "module", None) if cls and not is_class else None
            menu = getattr(identity, "menu", None) if identity else None

            # Resolve docs file via library service
            doc_file = app.library_service.get_component_doc_path(registry_key)

            with ui.column().classes("w-full h-full gap-0"):
                with hui.slot_header(label, icon=icon):
                    hui.icon_action("close", tooltip="Close", on_click=lambda ctx=context: self._close(ctx))

                with (
                    ui.column()
                    .classes("w-full p-4 gap-0")
                    .style("flex: 1; min-height: 0; overflow-y: auto;")
                ):
                    if description:
                        hui.hint(description).classes("mb-2")

                    # ── Deprecation banner ────────────────────────────────────
                    if deprecation_warning:
                        with (
                            ui.row()
                            .classes("items-start gap-2 mb-2 p-2 rounded")
                            .style(
                                "background: rgba(245,158,11,0.1); border: 1px solid rgba(245,158,11,0.4);"
                            )
                        ):
                            ui.icon("warning").classes("text-amber-500 text-base mt-0.5")
                            with ui.column().classes("gap-0"):
                                ui.label("Deprecated").classes("text-xs font-bold text-amber-500")
                                ui.label(deprecation_warning).classes(
                                    "text-xs hw-text-body whitespace-normal"
                                )

                    # ── Tags ──────────────────────────────────────────────────
                    if tags:
                        with ui.row().classes("gap-1 flex-wrap mb-2"):
                            for tag in tags:
                                hui.tag(str(tag), color="purple")

                    # ── Documentation ─────────────────────────────────────────
                    with hui.expansion_section(
                        "Documentation",
                        icon=hui.icon.library_docs,
                        default_open=True,
                        state=self._expansion,
                        panel_key="documentation",
                    ):
                        with ui.column().classes("w-full gap-0 py-2"):
                            if doc_file and doc_file.exists():
                                page = _without_title(
                                    doc_file.read_text(encoding="utf-8"), label, description
                                )
                                ui.markdown(page).classes("w-full text-sm hw-doc")
                            elif docstring := own_docstring(cls):
                                ui.markdown(docstring).classes("w-full text-sm hw-doc")
                            else:
                                ui.label("No documentation available.").classes(
                                    "hw-text-muted text-sm italic"
                                )

                    # ── Examples ──────────────────────────────────────────────
                    node_factory = getattr(app, "node_factory", None)
                    examples = (
                        node_factory.examples_using(registry_key)
                        if node_factory is not None and comp_type in ("nodes", "macros")
                        else []
                    )
                    if examples:
                        with hui.expansion_section(
                            "Examples",
                            icon=hui.icon.graph,
                            default_open=True,
                            state=self._expansion,
                            panel_key="examples",
                        ):
                            with ui.column().classes("w-full gap-0 py-2"):
                                for example in examples:
                                    self._render_example(context, registry_key, example)

                    # ── Identifiers ───────────────────────────────────────────
                    with hui.expansion_section(
                        "Identifiers",
                        icon=hui.icon.library_component,
                        default_open=False,
                        state=self._expansion,
                        panel_key="identifiers",
                    ):
                        with ui.column().classes("w-full gap-0 py-2"):
                            hui.info_row("Key", registry_key)
                            hui.info_row("Class", actual_name)
                            if module_path:
                                short = (module_path[:48] + "…") if len(module_path) > 50 else module_path
                                hui.info_row("Module", short, copy_value=module_path)
                            if source_file:
                                short = ("…" + source_file[-48:]) if len(source_file) > 50 else source_file
                                hui.info_row("File", short, copy_value=source_file)
                            if comp_type in ("nodes", "macros") and menu:
                                hui.info_row("Menu", menu)
                            self._render_usage(comp_type, module_path, actual_name)

    def _render_example(self, context, registry_key, example):
        """One example on this machine that places the component.

        The row shows the example's title, its library (and author) and its file; the tooltip
        its description, its version and the component's ports it wires. A click opens the
        file menu for an example (Load into Haystack, …; no editor: the raw file means
        nothing to a user). A downloaded example of a newer release than the
        installed library says so: it may use what this version lacks.
        """
        graph = example.graph
        sublabel = example.library + (f" · by {graph.author}" if graph.author else "")
        caption = graph.path
        if example.newer_version:
            caption = f"{graph.path} · made for {example.newer_version}, this project has an older release"
        row = hui.list_item(graph.label or graph.path, sublabel=sublabel, caption=caption)
        markers = [f"example-{example.library}-{graph.path}"]
        if example.newer_version:
            markers.append("example-newer")
        row.mark(*markers)
        set_hover_tip(row, graph.label or graph.path, description=_example_tip(graph, registry_key))
        row.on(
            "click",
            lambda e, path=example.file: self._open_file_menu(context, e.args, path),
            ["clientX", "clientY"],
        )

    def _open_file_menu(self, context: SessionContext, args: dict, path: Path) -> None:
        """Open the file menu for *path* at the click in *args* (``clientX``, ``clientY``)."""
        if self._menu_provider is None:
            from haybale_studio.editors.file_browser_menu.provider import SessionFileMenuProvider

            self._menu_provider = SessionFileMenuProvider(
                context=context, session=context.session, panel_registry=context.app.panel_registry
            )
        self._menu_provider.on_file_context(
            pos=(args.get("clientX", 0), args.get("clientY", 0)), path=path, example=True
        )

    @staticmethod
    def _render_usage(comp_type: str, module_path: str | None, actual_name: str) -> None:
        """The import line and, for types and widgets, how to use one in a node."""
        if comp_type == "types":
            hui.section_label("Usage")
            if module_path:
                hui.code_snippet(f"from {module_path} import {actual_name}", label="Import")
            hui.code_snippet(f"self.add({actual_name}.as_inlet('id', label='Label'))", label="Inlet port")
            hui.code_snippet(f"self.add({actual_name}.as_outlet('id', label='Label'))", label="Outlet port")
            hui.code_snippet(
                f"self.add({actual_name}.as_config('id', label='Label', default=...))",
                label="Config port",
            )
        elif comp_type == "widgets":
            hui.section_label("Usage")
            if module_path:
                hui.code_snippet(f"from {module_path} import {actual_name}", label="Import")
            hui.code_snippet(f"widget={actual_name}.config(properties={{}})", label="Widget config")
        elif comp_type == "nodes" and module_path:
            hui.section_label("Import")
            hui.code_snippet(f"from {module_path} import {actual_name}")

    def _close(self, context: SessionContext) -> None:
        """Clear active component and notify listeners."""
        # Assigning emits SessionContext.active_component on the bus.
        context.active_component = None


def _without_title(page: str, label: str, description: str) -> str:
    """*page* without the title and description lines the editor's header already shows.

    The generated page opens with ``# <label>`` and then the description, for a
    reader online; in the editor they would repeat the header right above.
    """
    lines = page.splitlines()
    if lines and lines[0].strip() == f"# {label}":
        lines = lines[1:]
    while lines and not lines[0].strip():
        lines = lines[1:]
    if description and lines and lines[0].strip() == description.strip():
        lines = lines[1:]
    return "\n".join(lines).lstrip("\n")


def _example_tip(graph, registry_key: str) -> str:
    """The example's description, its version and the ports of *registry_key* it wires, one per line."""
    lines = [graph.description] if graph.description else []
    if graph.version:
        lines.append(f"Version {graph.version}")
    wired = graph.uses.get(registry_key, [])
    if wired:
        lines.append(f"Wires {', '.join(wired)}")
    return "\n".join(lines)
