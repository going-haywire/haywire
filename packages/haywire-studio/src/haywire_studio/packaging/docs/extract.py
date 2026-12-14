from __future__ import annotations

import inspect
from pathlib import Path
from typing import Any

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.library.haybale_toml import read_haybale
from haywire.core.library.kinds import kind_registry_map, own_docstring
from haywire.core.node.base import BaseNode
from haywire.core.node.inspector import NodeInstanceInspector
from haywire_studio.packaging.docs.model import ComponentRecord, LibraryDoc


def _extra_for_kind(kind: str, cls: Any, identity: Any) -> dict[str, Any]:
    """Kind-specific introspected payload.

    Only reads declared class/identity data — never infers. Unknown kinds return {}.
    """
    if kind == "type":
        return {
            "wire_type": identity.wire_type.id if getattr(identity, "wire_type", None) is not None else None,
            "default": getattr(identity, "default", None),
            "widget_key": getattr(identity, "widget_key", None),
            "color": getattr(identity, "color", None),
            "parents": _type_parents(cls, identity),
        }
    if kind == "adapter":
        cf = getattr(identity, "converts_from", None)
        ct = getattr(identity, "converts_to", None)
        return {
            "converts_from": getattr(getattr(cf, "class_identity", None), "registry_key", None),
            "converts_to": getattr(getattr(ct, "class_identity", None), "registry_key", None),
            "priority": getattr(identity, "priority", 0),
        }
    if kind == "farmhand":
        from haywire.core.farmhand import derive_input_schema

        annotations = getattr(identity, "annotations", None)
        return {
            "input_schema": cls.input_schema()
            if hasattr(cls, "input_schema")
            else derive_input_schema(cls.run),
            "annotations": vars(annotations) if annotations is not None else {},
        }
    if kind == "widget":
        return {
            "min_width": getattr(identity, "min_width", None),
            "min_height": getattr(identity, "min_height", None),
            "max_height": getattr(identity, "max_height", None),
        }
    if kind == "panel":
        surface = getattr(identity, "surface", None)
        return {
            "surface": getattr(surface, "id", None),
            "hosts": [getattr(h, "id", None) for h in getattr(identity, "hosts", ())],
            "order": getattr(identity, "order", None),
        }
    if kind == "editor":
        return {
            "default_slot": getattr(identity, "default_slot", None),
            "opens": str(getattr(identity, "opens", "")),
            "order": getattr(identity, "order", None),
        }
    if kind == "theme":
        return {"theme_type": getattr(identity, "theme_type", "")}
    return {}


def _type_parents(cls: Any, identity: Any) -> list[str]:
    """The registry keys of the registered types *cls* derives from, nearest first.

    A registered type carries its own identity; an edge passes a value of a type into a
    port of any of these, and converts it through their adapters.
    """
    own = getattr(identity, "registry_key", None)
    parents: list[str] = []
    for base in getattr(cls, "__mro__", ())[1:]:
        key = getattr(base.__dict__.get("class_identity"), "registry_key", None)
        if isinstance(key, str) and key != own and key not in parents:
            parents.append(key)
    return parents


def _node_bases(cls: Any, library_folder: Path) -> list[str]:
    """Names of the public, unregistered node classes under *library_folder* that *cls* inherits from."""
    names: list[str] = []
    for base in cls.__mro__[1:]:
        # A registered class carries its own identity; an inherited one belongs to a subclass.
        if base is BaseNode or not issubclass(base, BaseNode) or "class_identity" in base.__dict__:
            continue
        if base.__name__.startswith("_"):
            continue
        try:
            source = Path(inspect.getfile(base)).resolve()
        except TypeError:
            continue
        if library_folder in source.parents:
            names.append(base.__name__)
    return names


def _record_from_class(kind: str, key: str, cls: Any) -> ComponentRecord:
    identity = cls.class_identity
    return ComponentRecord(
        registry_key=key,
        kind=kind,
        library_id=key.split(":")[0],
        label=getattr(identity, "label", "") or "",
        description=getattr(identity, "description", "") or "",
        deprecation=getattr(identity, "deprecation_warning", "") or "",
        hidden=bool(getattr(identity, "hidden", False)),
        search_tags=list(getattr(identity, "search_tags", []) or []),
        menu=getattr(identity, "menu", "") or "",
        docstring=own_docstring(cls),
        instructions=getattr(identity, "instructions", "") or "",
        ports=[],
        settings=[],
        extra=_extra_for_kind(kind, cls, identity),
        template=bool(getattr(identity, "template", False)),
        class_name=getattr(cls, "__name__", ""),
    )


def _node_record(
    kind: str, key: str, cls: Any, graph: BaseGraph, library_folder: Path | None = None
) -> ComponentRecord:
    """Build a node's ComponentRecord by instantiating it in a throwaway graph.

    Ports/settings can only be read off a live instance (declared purely at
    the class level they don't exist yet), so nodes get a different path from
    the other kinds: a headless build via ``create_node_wrapper``, then
    ``NodeInstanceInspector`` over the resulting ``BaseNode``. A node that
    cannot instantiate headlessly still gets a thin doc from its class alone,
    and its record carries the error for the coverage report; a port list is
    never fabricated.

    A macro takes this path too: it is documented by its interface, which is
    the pins its placement mirrors from the template's boundary nodes, and
    those exist only once a card is built.

    Args:
        kind: ``"node"`` or ``"macro"`` — recorded as the component's kind.
        library_folder: The library's folder. When given, the record lists the
            node bases defined there (see ``ComponentRecord.node_bases``).
    """
    base = _record_from_class(kind, key, cls)
    build_error = ""
    try:
        wrapper = graph.create_node_wrapper(key, position=(0, 0))
        if wrapper is None:
            raise RuntimeError(f"create_node_wrapper returned None for '{key}'")
        inspector = NodeInstanceInspector(wrapper.node)
        ports = inspector.ports()
        settings = inspector.settings()
    except Exception as exc:
        # The page still gets written from the class alone; the coverage report names the error.
        ports, settings = [], []
        build_error = f"{type(exc).__name__}: {exc}"
    return ComponentRecord(
        registry_key=base.registry_key,
        kind=kind,
        library_id=base.library_id,
        label=base.label,
        description=base.description,
        deprecation=base.deprecation,
        hidden=base.hidden,
        search_tags=base.search_tags,
        menu=base.menu,
        docstring=base.docstring,
        instructions=base.instructions,
        ports=ports,
        settings=settings,
        extra={},
        template=base.template,
        class_name=base.class_name,
        build_error=build_error,
        node_bases=_node_bases(cls, library_folder)
        if library_folder is not None and isinstance(cls, type)
        else [],
    )


def extract_library(service: Any, library_id: str) -> LibraryDoc:
    lib_identity = service.get_library_registry().get_library_identity(library_id)
    records: list[ComponentRecord] = []
    graph = BaseGraph(filestem="docs", validation_scheduler=SyncScheduler())
    library_folder = Path(lib_identity.folder_path).resolve()
    for kind, registry_cls in kind_registry_map().items():
        registry = service_registry(service, registry_cls)
        for key in registry.list_names():
            parts = key.split(":")
            if len(parts) != 3 or parts[1] != kind or parts[0] != library_id:
                continue
            cls = registry.get(key)
            if cls is None:
                continue
            # A macro is documented like a node, by the interface a placement
            # of it carries.
            if kind in ("node", "macro"):
                records.append(_node_record(kind, key, cls, graph, library_folder))
            else:
                records.append(_record_from_class(kind, key, cls))
    records.sort(key=lambda r: r.registry_key)
    # Description off haybale.toml: docs are regenerated after an edit, and
    # regenerating them from an identity built at import would bake the
    # pre-edit prose into the output.
    row = read_haybale(Path(lib_identity.folder_path))
    return LibraryDoc(
        library_id=library_id,
        label=lib_identity.label,
        version=lib_identity.version,
        description=row.description,
        components=records,
    )


def service_registry(service: Any, registry_cls: type) -> Any:
    """Fetch a registry instance from the service by its class."""
    return service.injector.get(registry_cls)
