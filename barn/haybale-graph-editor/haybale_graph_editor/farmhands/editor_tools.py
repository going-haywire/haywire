"""haybale-graph-editor_* MCP tools: query, inspect, structural edits, set_property, promotion, undo/redo.

Every mutating tool opens exactly one undo fence FIRST (ctx.fence(editor)); the host
closes it when the call ends, so one tool call is one undo gesture. The tool then
broadcasts GraphDataMutated after success.
undo/redo drive the SHARED human+agent timeline.

Read tools split by breadth: query_graph is the MAP (topology of every node and
edge, no values), inspect_node is the INSPECTOR (one node's live port/settings
values, schema and health). inspect_node and set_property are counterparts — a
row's flat ``name`` is what set_property takes, and its ``accessor`` is what
promote_setting takes.
"""

from __future__ import annotations

from typing import Any

from haywire.api import PortType
from haywire.api.workbench import (
    AccessTier,
    Farmhand,
    FarmhandContext,
    FarmhandError,
    GraphDataMutated,
    LevelMode,
    ToolAnnotations,
    farmhand,
    truncation_note,
)
from haywire.core.graph.arrange import ArrangeGaps, ArrangeScope, arrange_layout
from haywire.core.graph.edit_route import EditRoute
from haywire.core.graph.setting_owner import SettingOwner
from haywire.core.node.inspector import NodeInstanceInspector, PortInfo, SettingInfo, _port_type_key
from haywire.core.undo.origin import StepOrigin

_READ_ONLY = ToolAnnotations(read_only_hint=True)
_MUTATING = ToolAnnotations()


def _editor(ctx: FarmhandContext, binding_id: str):
    from haybale_graph_editor.states.graph_app_state import GraphAppState

    container = ctx.state(GraphAppState).get(binding_id)
    if container is None:
        raise FarmhandError(
            "graph_not_found",
            f"No open graph '{binding_id}'.",
            ids={"binding_id": binding_id},
            help=(
                "Run haybale-haystack_list_graphs to see open graphs, or haybale-haystack_open_graph to "
                "open one."
            ),
        )
    return container.editor.with_origin(StepOrigin(ctx.principal, None, "farmhand"))


def _node(editor, node_id):
    wrapper = editor.get_node_wrapper(node_id)
    if wrapper is None:
        raise FarmhandError(
            "node_not_found",
            f"No node '{node_id}'.",
            ids={"node_id": node_id},
            help="Run haybale-graph-editor_query_graph to list the node ids in this graph.",
        )
    return wrapper


def _port_direction(port) -> str:
    if port.is_swinglet():
        return "swinglet"
    if port.is_inlet():
        return "inlet"
    if port.is_outlet():
        return "outlet"
    return "config"


def _wire_fields(port) -> dict:
    """The port's wire key and role, as Farmhand reports them."""
    return {
        "wire_type": port.wire_key,
        "role": port.wire_type.role.value if port.wire_type is not None else None,
    }


def _port_row(pid: str, port, detail: bool) -> dict:
    row = {"id": pid, "direction": _port_direction(port), **_wire_fields(port)}
    if detail:
        row.update(
            {
                "data_type": _port_type_key(port),
                "takes_many_links": port.takes_many_links,
                "is_linked": port.is_linked(),
                "link_count": len(port._get_linked_edges_uuid()),
                "use_mode": port.use_mode,
                "promoted": port.promoted,
                "has_widget": port.widget_key is not None,
                "is_linked_lazy": port.is_linked_lazy,
            }
        )
        if port.single_link:
            row["single_link"] = True
        if port.is_swinglet():
            row["outgoing_takes_many"] = port.outgoing.takes_many
    return row


def _node_row(wrapper, detail: bool = False) -> dict:
    node = wrapper.node
    return {
        "node_id": wrapper.node_id,
        "registry_key": node.class_identity.registry_key,
        "ports": [_port_row(pid, port, detail) for pid, port in node.ports.items()],
    }


# ---------------------------------------------------------------------------
# inspect_node row builders
#
# Both ports and settings keep their UI constraints in the SAME place —
# widget_config["properties"] (min/max folded in at setting.__set_name__ time,
# options for CHOICES, vec_meta for vectors) — so one extraction helper serves
# both kinds. widget_config may legitimately hold a live callable at
# properties["options"] (resolved by MenuWidget at every build(), and only
# reachable here on a PROMOTED port — DataPort.__post_init__ rejects a
# non-serializable widget_config on a plain port). We resolve it the same way
# the widget does, and drop anything else that can't cross a JSON boundary
# rather than leaking an object repr to the agent.
# ---------------------------------------------------------------------------


def _properties_bag(widget_config) -> dict:
    """The ``properties`` sub-dict of a widget_config, in either spelling.

    ``widget_config`` accepts a ``{"properties": {...}}`` wrapper or a bare
    properties dict — both are equivalent per the ``setting`` docstring.
    """
    if not isinstance(widget_config, dict):
        return {}
    props = widget_config.get("properties")
    return props if isinstance(props, dict) else widget_config


# Row keys a widget property must never overwrite: the agent's write handles
# (name/accessor) and the value semantics it reasons about. A third-party
# widget is free to name a property 'value'; silently clobbering the row's own
# value would corrupt the read->write round-trip, so reserved keys win.
_RESERVED_ROW_KEYS = frozenset(
    {
        "name",
        "accessor",
        "kind",
        "value",
        "value_omitted",
        "is_set",
        "default",
        "type",
        "error",
        "mirrors",
        "graph_mirror",
        "promoted",
        "promoted_as",
        "ui_state",
        "direction",
        "wire_type",
        "role",
        "data_type",
        "is_linked",
    }
)


def _constraints(widget_config, settings=None) -> dict:
    """JSON-safe constraint hints an agent needs before writing a value.

    Resolves a callable ``options`` (the documented dynamic-dropdown
    mechanism; a one-argument callable gets *settings*, the field's bag) and
    drops any entry that cannot be serialized, so an exotic widget config
    degrades to fewer hints instead of an object repr.
    """
    from haywire.core.types.utils import is_cattrs_serializable, resolve_options

    out: dict = {}
    for key, value in _properties_bag(widget_config).items():
        if key in _RESERVED_ROW_KEYS:
            continue
        if key == "options" and callable(value):
            # Same contract as MenuWidget.build(): resolve at read time so
            # the agent sees the live valid set. A probe against absent
            # hardware must not fail the whole inspection.
            try:
                value = resolve_options(value, settings)
            except Exception as exc:
                out["options_unavailable"] = str(exc)
                continue
        ok, _ = is_cattrs_serializable(value)
        if ok:
            out[key] = value
    return out


def _jsonable(value) -> bool:
    """True if *value* survives a JSON boundary without a str() fallback.

    Vec2i/Vec3f/... are ``list`` subclasses and Color/Icon are ``str``, so
    every settings type passes; an arbitrary port BaseType (mesh, frame) does
    not and is reported as omitted rather than stringified into the payload.
    """
    return value is None or isinstance(value, (bool, int, float, str, list, dict))


def _inspect_port_row(pid: str, port, data: str, expand: bool = False) -> dict:
    """One port at the requested depth. ``name`` is the join key across depths."""
    row: dict = {"name": pid}
    # A hidden port is not rendered in the studio at all, so an agent reading it
    # in full works from a different reality than the user it shares the graph
    # with. Collapse to existence-only unless asked for by name.
    if port.hidden and not expand:
        return {"name": pid, "hidden": True}
    if data == "info":
        # The orientation payload: what this port IS, per its author. Grouping
        # by direction upstream makes the direction key itself redundant.
        info = PortInfo(
            id=pid,
            direction=_port_direction(port),
            label=port.label or "",
            description=port.description or "",
            **_wire_fields(port),
            data_type=_port_type_key(port),
            hidden=bool(port.hidden),
            deprecation=port.deprecation_warning or "",
        )
        row["label"] = info.label
        row["description"] = info.description
        row["wire_type"] = info.wire_type
        row["role"] = info.role
        row["data_type"] = info.data_type
        if info.hidden:
            row["hidden"] = True
        if info.deprecation:
            row["deprecated"] = info.deprecation
        return row

    row["is_linked"] = port.is_linked()
    row["promoted"] = port.promoted
    try:
        value = port.get_value()
    except Exception as exc:
        row["error"] = str(exc)
        return row
    # A linked inlet is driven by its edge — writing it is pointless, so the
    # agent needs is_linked next to the value to judge whether a write sticks.
    if _jsonable(value):
        row["value"] = value
    else:
        row["value_omitted"] = type(value).__name__

    if data == "all":
        row["data_type"] = _port_type_key(port)
        row.update(_wire_fields(port))
        row["use_mode"] = port.use_mode
        row["takes_many_links"] = port.takes_many_links
        if port.is_swinglet():
            row["outgoing_takes_many"] = port.outgoing.takes_many
        if port.single_link:
            row["single_link"] = True
        row.update(_constraints(port.widget_config))
    return row


def _inspect_setting_row(
    bag, accessor: str, name: str, descriptor, data: str, info: SettingInfo, expand: bool = False
) -> dict:
    """One settings field at the requested depth.

    ``name`` is the flat handle ``haybale-graph-editor_set_property`` takes and the key
    that joins an ``info`` row to its ``value``/``all`` counterpart;
    ``accessor`` is the bag handle ``haybale-graph-editor_promote_setting`` takes.
    ``info`` is this field's schema, pre-computed once by ``NodeInstanceInspector``.
    """
    row: dict = {"name": name, "accessor": accessor}

    # HIDDEN removes the row from the properties panel entirely (a category
    # whose every field is hidden loses its header too), so these fields are
    # inaccessible to the human sharing this graph. Report existence — the
    # gate can flip and the field become live — but not schema the agent
    # cannot act on. Naming it in by_name expands it in full.
    if not expand and bag._effective_ui_state(name).name == "HIDDEN":
        row["ui_state"] = "hidden"
        if data == "info":
            row["category"] = info.category
        return row

    if data == "info":
        row["label"] = info.label
        row["description"] = info.description
        row["category"] = info.category
        return row

    try:
        row["value"] = getattr(bag, name)
        # is_set is the write-relevant opinion: a field that merely INHERITS a
        # value is not overridden here, and writing its current value is a
        # no-op (setting.__set__ returns early on equality).
        row["is_set"] = bag._is_set(descriptor)
        default = descriptor._default
        row["default"] = default() if callable(default) else default
    except Exception as exc:
        # _cell_for raises for a descriptor that bypassed IType enforcement —
        # a genuine bug. Report it per-field so one broken field can't blind
        # the agent to the other 28.
        row["error"] = str(exc)
        return row

    if data == "all":
        itype = getattr(descriptor, "_type", None)
        row["type"] = getattr(itype, "__name__", None)
        if descriptor.is_mirror:
            row["mirrors"] = descriptor._mirror_key or None
        if descriptor.is_graph_mirror:
            row["graph_mirror"] = True
        if bag._is_promoted(name):
            direction = bag._get_promoted_direction(name)
            row["promoted_as"] = direction.value if direction is not None else None
        # Composed presentation state (imperative seed + enabled_when /
        # visible_when gates), severity-max. watch() seeds DISABLED — read-only is
        # convention, not enforcement (a direct write still lands), so report the
        # state and let the agent decide rather than promising a guarantee.
        ui_state = bag._effective_ui_state(name)
        if ui_state.name != "NORMAL":
            row["ui_state"] = ui_state.name.lower()
        row.update(_constraints(descriptor.widget_config, bag))
        # The only constraint that actually REJECTS a write. min/max above are
        # UI hints and are not enforced, so without this the agent sees the
        # decorative constraint and not the real one. The predicate is an opaque
        # Callable[[Any], bool] — presence, __name__ and first docstring line are
        # all that is recoverable; the agent cannot evaluate it locally.
        validator = getattr(descriptor, "_validator", None)
        if validator is not None:
            vrow: dict = {"name": getattr(validator, "__name__", None)}
            doc = (getattr(validator, "__doc__", None) or "").strip().splitlines()
            if doc:
                vrow["doc"] = doc[0].strip()
            row["validator"] = vrow
    return row


class _Filters:
    """The four selection axes, ANDed across axes and ORed within each.

    Split into one parameter per axis because the values are drawn from
    different namespaces: names and bag accessors are code-declared
    identifiers, a category is a free-text display label, and a direction is
    a closed enum. A single combined filter could not tell the ``depth`` bag
    from a ``"Depth"`` category, which would make the ``unmatched`` report
    untrustworthy.

    ``dirs`` applies to ports only — ports carry no bag or category, so they
    do not route through :meth:`keeps` at all.
    """

    def __init__(self, names: list[str], bags: list[str], cats: list[str], dirs: list[str]) -> None:
        self.names = set(names)
        self.bags = set(bags)
        self.cats = set(cats)
        self.dirs = set(dirs)
        self.hit_names: set[str] = set()
        self.hit_bags: set[str] = set()
        self.hit_cats: set[str] = set()
        self.hit_dirs: set[str] = set()

    @property
    def active(self) -> bool:
        return bool(self.names or self.bags or self.cats)

    def keeps(self, name: str, accessor: str, category: str) -> bool:
        """True if this row survives every active axis (AND across axes)."""
        if self.bags:
            if accessor not in self.bags:
                return False
            self.hit_bags.add(accessor)
        if self.cats:
            if category not in self.cats:
                return False
            self.hit_cats.add(category)
        if self.names:
            if name not in self.names:
                return False
            self.hit_names.add(name)
        return True

    def note_existing(self, name: str, accessor: str, category: str) -> None:
        """Record that these identifiers exist, regardless of AND outcome.

        ``unmatched`` must mean "no such thing on this node", not "excluded by
        a sibling axis" — otherwise a valid narrowing call reports phantom typos.
        """
        if name in self.names:
            self.hit_names.add(name)
        if accessor in self.bags:
            self.hit_bags.add(accessor)
        if category in self.cats:
            self.hit_cats.add(category)

    def unmatched(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for key, asked, hit in (
            ("by_name", self.names, self.hit_names),
            ("by_bag", self.bags, self.hit_bags),
            ("by_category", self.cats, self.hit_cats),
            ("by_dir", self.dirs, self.hit_dirs),
        ):
            missing = sorted(asked - hit)
            if missing:
                out[key] = missing
        return out


def _settings_payload(node, accessors: list[str], data: str, filters: _Filters):
    """Settings rows nested by bag, then by author category at ``info`` depth.

    Bag is the outer key because it is the code-declared identity (and the
    handle ``promote_setting`` takes), while ``category`` is a display label an
    author may reuse across bags — a flat category map would silently merge
    fields from different bags.
    """
    schema = {(s.bag, s.name): s for s in NodeInstanceInspector(node).settings()}

    # Per bag: {category: [rows]} at info depth, a flat [rows] list deeper.
    out: dict[str, dict[str, list[dict]] | list[dict]] = {}
    for accessor in accessors:
        bag = getattr(node, accessor, None)
        if bag is None:
            continue
        rows: list[dict] = []
        for name, descriptor in type(bag)._settings_descriptors().items():
            info = schema[(accessor, name)]
            category = info.category
            filters.note_existing(name, accessor, category)
            if filters.active and not filters.keeps(name, accessor, category):
                continue
            # An explicitly named field is expanded even when hidden: naming it
            # IS the explicit request. Bulk selectors (bag/cat) do not expand.
            expand = name in filters.names
            rows.append(_inspect_setting_row(bag, accessor, name, descriptor, data, info, expand))
        if not rows:
            continue
        if data == "info":
            grouped: dict[str, list[dict]] = {}
            for row in rows:
                grouped.setdefault(row.pop("category", "root"), []).append(row)
            out[accessor] = grouped
        else:
            out[accessor] = rows
    return out


def _cause_of(exc: object) -> str | None:
    """The wrapped exception's type and text, or ``None`` when *exc* wraps none."""
    cause = getattr(exc, "cause", None)
    return cause() if callable(cause) else None


def _state_row(wrapper) -> dict:
    """Lifecycle state: which stage failed, and why.

    The per-stage booleans are the primary diagnostic after an agent edits a
    node's source and hot-reloads it — is_imported False is a syntax/import
    error, is_instantiated False a constructor bug, is_structural False a bad
    port declaration. Tracebacks stay in haybale-studio_get_errors.
    """
    state = wrapper.state
    errors = state.get_errors() or []
    stages = (
        "error_import",
        "error_instantiate",
        "error_initialize",
        "error_structural",
        "error_test",
        "error_custom",
        "error_runtime",
    )
    return {
        "is_valid": state.is_valid(),
        "is_stand_in": wrapper.is_stand_in,
        "is_registered": state.is_registered,
        "is_imported": state.is_imported,
        "is_instantiated": state.is_instantiated,
        "is_initialized": state.is_initialized,
        "is_structural": state.is_structural,
        "has_test_passed": state.has_test_passed,
        "errors": [
            {"stage": stage, "message": str(exc), "cause": _cause_of(exc)}
            for stage in stages
            if (exc := getattr(state, stage, None)) is not None
        ],
        "warnings": [str(w) for w in state.warnings],
        "total_errors": len(errors),
    }


def _edge_error(edge) -> str | None:
    """The edge's main error message (state-prioritised), or None when healthy."""
    err = edge.state.get_error()
    return getattr(err, "message", None) if err is not None else None


def _edge_style(edge) -> dict | None:
    """An edge's look by style field.

    Every field its bag declares while it validates, else the
    values it saved; ``None`` for an edge whose wire type declares no style.
    """
    bag = edge.style
    if bag is not None:
        from haywire.api import settings_fields

        return {name: getattr(bag, name) for name in settings_fields(type(bag))}
    saved = edge.style_values()
    return saved or None


def _edge_row(edge, detail: bool = False) -> dict:
    row = {
        "edge_id": edge.edge_id,
        "source_node": edge.source_node_id,
        "outlet": edge.outlet_port_id,
        "sink_node": edge.sink_node_id,
        "inlet": edge.inlet_port_id,
        "wire_type": edge.wire_type.id if edge.wire_type is not None else None,
        "role": edge.wire_type.role.value if edge.wire_type is not None else None,
    }
    if detail:
        # chain_adapter_keys is the BUILT chain (ordered adapter registry keys):
        # empty => endpoints type-compatible (direct); non-empty => coercion inserted.
        adapters = list(edge.edge.chain_adapter_keys)
        row.update(
            {
                "is_functional": edge.is_functional(),
                "is_linked": edge.state.is_linked,
                "propagation": edge.propagation.value if edge.propagation is not None else None,
                "propagation_locked": edge.locked_propagation is not None,
                "style": _edge_style(edge),
                "adapter_chain": adapters,
                "has_adapters": bool(adapters),
                "error": _edge_error(edge),
            }
        )
    return row


#: Longest `description` shipped in a query_graph payload. It is free text and
#: the tool warns against unfocused calls, so it is truncated rather than
#: allowed to dominate the response.
_DESCRIPTION_BUDGET = 280

#: The editable metadata fields — exactly the fields on the `meta` bag.
_META_FIELDS = ("label", "description", "author", "version")


def _metadata_row(graph) -> dict:
    """Document metadata for a graph: the editable bag plus read-only stamps."""
    meta = graph.meta
    row = {field: getattr(meta, field) for field in _META_FIELDS}
    description = row["description"] or ""
    if len(description) > _DESCRIPTION_BUDGET:
        row["description"] = description[:_DESCRIPTION_BUDGET] + "…"
        row["description_truncated"] = True
    row["filestem"] = graph.filestem
    row["created_at"] = graph.created_at
    row["modified_at"] = graph.modified_at
    return row


@farmhand(
    label="Query graph",
    description="Nodes (with ports) and edges of an open graph.",
    instructions=(
        "Nodes (with ports) and edges of an open graph. Pass detail=true for the full "
        "per-port setup (data_type, takes_many_links, outgoing_takes_many on a swinglet only, "
        "single_link when set, is_linked, link_count, use_mode, "
        "promoted, has_widget, is_linked_lazy) AND per-edge health (is_functional, is_linked, "
        "propagation, propagation_locked, style, adapter_chain, has_adapters, error; style is the "
        "edge's colour, width, dash and heads for a styled edge, null otherwise); default returns the "
        "base id/direction/wire_type/role per port and id/topology/wire_type/role per edge."
    ),
    registry_id="query_graph",
    annotations=_READ_ONLY,
    requires=AccessTier.VIEW,
)
class GraphEditorQueryGraphTool(Farmhand):
    async def run(
        self,
        ctx: FarmhandContext,
        binding_id: str,
        limit: int = 100,
        offset: int = 0,
        detail: bool = False,
    ) -> dict:
        editor = _editor(ctx, binding_id)
        nodes = [_node_row(w, detail) for w in editor.list_node_wrappers()]
        edges = [_edge_row(e, detail) for e in editor.list_edges()]
        total = len(nodes)
        page = nodes[offset : offset + limit]
        result = {
            "summary": (
                f"{total} nodes, {len(edges)} edges in {binding_id}."
                f"{truncation_note(len(page), total, offset)}"
            ),
            "nodes": page,
            "edges": edges,
            "total": total,
            # Orientation info: "what is this graph for" is unanswerable from
            # node topology alone, and folding it in costs no new tool slot.
            "metadata": _metadata_row(editor.graph),
        }
        if page:
            result["help"] = (
                f"Run haybale-graph-editor_inspect_node binding_id={binding_id!r} node_id=<id> "
                f"get=['summary'] to survey one node's bags before pulling them"
                + ("." if detail else ", or re-run with detail=true for full port/edge health.")
            )
        else:
            result["help"] = (
                f"Graph is empty — run haybale-graph-editor_add_node binding_id={binding_id!r} "
                f"registry_key=<key> (find keys with haybale-studio_list_components kind=node)."
            )
        return result


_SECTIONS = ("summary", "node_id", "ports", "settings", "props", "state")
_DATA_LEVELS = ("info", "value", "all")
_DIRECTIONS = ("inlet", "swinglet", "outlet", "config")


@farmhand(
    label="Inspect node",
    description="One node's ports, settings, and health, at a chosen depth.",
    instructions="Drill down on ONE node in three steps — name only the sections and depth you "
    "need, because a node can carry 30+ settings fields and an unfocused call wastes most of "
    "what it returns. The read counterpart to haybale-graph-editor_set_property: a row's 'name' is "
    "exactly what you pass back as name=, and it joins a row across all depths.\n"
    "Typical drill-down: get=['summary'] (returns setting_counts per bag, so you can see which "
    "bags are big) -> get=['settings'] by_bag=['the_relevant_bag'] at data='info' to learn "
    "what exists -> data='value' or 'all' with by_name=['the_one_field'].\n"
    f"get: any of {', '.join(_SECTIONS)} (required, non-empty)\n"
    "  summary: always returned — identity, per-bag setting_counts, validity (name it alone for "
    "a cheap survey)\n"
    "  node_id: node_id + registry_key\n"
    "  ports: ports grouped as inlets/swinglets/outlets/configs (a swinglet may be either end of an edge)\n"
    "  settings: author-declared settings bags, nested {bag: {category: [rows]}} at data='info' "
    "and {bag: [rows]} deeper — never a flat list, so bag identity is always explicit\n"
    "  props: framework properties (position, size, locked, skin) — never mixed into settings\n"
    "  state: is_valid + per-stage lifecycle booleans + errors [{stage, message, cause}] + warnings; "
    "read this after editing a node's source to learn WHICH stage failed; is_stand_in True = an "
    "error node holds the place of a node whose class cannot be built (fix the class, then reset)\n"
    f"data: one of {', '.join(_DATA_LEVELS)} (default info) — how much per row\n"
    "  info: what it IS — label, description, category/data_type. NO values. Start here.\n"
    "  value: what it is SET to — value, is_set, default, is_linked\n"
    "  all: value plus everything writable — type, min/max/options, mirrors, ui_state, use_mode, "
    "validator\n"
    "Four independent filters, ANDed together (each defaults to [] = no constraint). Values that "
    "match nothing on this node come back under 'unmatched', keyed by which filter missed.\n"
    "  by_name: exact field or port names, e.g. ['confidence_threshold']\n"
    "  by_bag: settings-bag accessors, e.g. ['depth'] returns that whole bag (see the "
    "per-bag counts in summary to pick one)\n"
    "  by_category: author category labels, e.g. ['Exposure']\n"
    f"  by_dir: port directions, any of {', '.join(_DIRECTIONS)} — PORTS ONLY. Ports carry no bag "
    "or category, so by_bag/by_category exclude them outright; combining either with by_dir "
    "returns no ports and reports by_dir under 'unmatched'.\n"
    "Value notes: a port holding a non-JSON value (mesh, frame) reports value_omitted instead "
    "of value. A field hidden by its node's own gating (e.g. a disabled feature flag) is NOT "
    "shown to the user either, so it collapses to {name, ui_state:'hidden'} — name it in "
    "by_name to expand it. is_set=false means the field INHERITS its value — writing the "
    "same value back is a silent no-op. min/max are UI hints and are NOT enforced on writes. The "
    "validator IS enforced: at data='all' a field carrying one reports validator {name, doc} — "
    "the predicate is opaque, so you cannot pre-check a value, and a rejected write is dropped "
    "silently by the framework; set_property verifies the write and reports the rejection.",
    registry_id="inspect_node",
    annotations=_READ_ONLY,
    requires=AccessTier.VIEW,
)
class GraphEditorInspectNodeTool(Farmhand):
    input_schema_override = {
        "type": "object",
        "properties": {
            "binding_id": {"type": "string"},
            "node_id": {"type": "string"},
            "get": {
                "type": "array",
                "items": {"type": "string", "enum": list(_SECTIONS)},
                "minItems": 1,
            },
            "data": {"type": "string", "enum": list(_DATA_LEVELS)},
            "by_name": {"type": "array", "items": {"type": "string"}},
            "by_bag": {"type": "array", "items": {"type": "string"}},
            "by_category": {"type": "array", "items": {"type": "string"}},
            "by_dir": {"type": "array", "items": {"type": "string", "enum": list(_DIRECTIONS)}},
        },
        "required": ["binding_id", "node_id", "get"],
    }

    async def run(
        self,
        ctx: FarmhandContext,
        binding_id: str,
        node_id: str,
        get: list[str] | None = None,
        data: str = "info",
        by_name: list[str] | None = None,
        by_bag: list[str] | None = None,
        by_category: list[str] | None = None,
        by_dir: list[str] | None = None,
    ) -> dict:
        # The published schema comes from input_schema_override above, so these
        # defaults are internal only — normalizing None here cannot change the
        # tool's advertised contract.
        by_name = by_name or []
        by_bag = by_bag or []
        by_category = by_category or []
        by_dir = by_dir or []

        editor = _editor(ctx, binding_id)
        wrapper = _node(editor, node_id)
        node = wrapper.node

        sections = list(dict.fromkeys(get or []))
        if not sections:
            raise FarmhandError(
                "no_section_selected",
                f"get= must name at least one section: {', '.join(_SECTIONS)}.",
                ids={"node_id": node_id},
            )
        unknown = [s for s in sections if s not in _SECTIONS]
        if unknown:
            raise FarmhandError(
                "unknown_section",
                f"Unknown get= section(s): {', '.join(unknown)}. Valid: {', '.join(_SECTIONS)}.",
                ids={"node_id": node_id, "unknown": ",".join(unknown)},
            )
        if data not in _DATA_LEVELS:
            raise FarmhandError(
                "unknown_data_level",
                f"Unknown data level '{data}'. Valid: {', '.join(_DATA_LEVELS)}.",
                ids={"node_id": node_id, "data": data},
            )

        bad_dirs = [d for d in by_dir if d not in _DIRECTIONS]
        if bad_dirs:
            raise FarmhandError(
                "unknown_direction",
                f"Unknown by_dir value(s): {', '.join(bad_dirs)}. Valid: {', '.join(_DIRECTIONS)}.",
                ids={"node_id": node_id, "unknown": ",".join(bad_dirs)},
            )

        filters = _Filters(by_name, by_bag, by_category, by_dir)

        # props IS a settings bag (it sits in _settings_bags beside author bags),
        # so the settings section must exclude it explicitly or every node grows
        # 13 framework rows.
        bags = list(type(node)._settings_bags)
        author_bags = [b for b in bags if b != "props"]

        result: dict = {}
        if "node_id" in sections:
            result["node_id"] = wrapper.node_id
            result["registry_key"] = node.class_identity.registry_key
        if "ports" in sections:
            # Grouped by direction: it is how ports are declared
            # (as_inlet/as_outlet/as_config) and how an agent wiring an edge
            # thinks, and it makes a per-row direction key redundant.
            groups: dict[str, list[dict]] = {"inlets": [], "swinglets": [], "outlets": [], "configs": []}
            for pid, port in node.ports.items():
                # Ports have no bag or category, so those axes exclude them
                # outright rather than matching everything. by_dir is then
                # left unhit on purpose: combining it with by_bag/by_category
                # is a caller confusion worth surfacing under 'unmatched',
                # not silently swallowing.
                if filters.bags or filters.cats:
                    continue
                direction = _port_direction(port)
                if filters.dirs:
                    if direction not in filters.dirs:
                        continue
                    filters.hit_dirs.add(direction)
                if pid in filters.names:
                    filters.hit_names.add(pid)
                elif filters.names:
                    continue
                bucket = {"inlet": "inlets", "swinglet": "swinglets", "outlet": "outlets"}.get(
                    direction, "configs"
                )
                groups[bucket].append(_inspect_port_row(pid, port, data, expand=pid in filters.names))
            result["ports"] = {k: v for k, v in groups.items() if v}
        if "settings" in sections:
            result["settings"] = _settings_payload(node, author_bags, data, filters)
        if "props" in sections:
            result["props"] = _settings_payload(node, [b for b in bags if b == "props"], data, filters)
        if "state" in sections:
            result["state"] = _state_row(wrapper)

        # A filter value that matched nothing is reported per-axis rather than
        # silently absent: "typo" and "does not exist" must not look identical
        # to an agent about to write.
        missing = filters.unmatched()
        if missing:
            result["unmatched"] = missing

        # summary is unconditional (canon: every result carries one) and is the
        # whole payload when it was the only section named. Per-bag counts turn
        # the survey call into an informed choice about what to fetch next —
        # without them, requesting 'settings' is all-or-nothing.
        bag_counts = {b: len(type(getattr(node, b))._settings_descriptors()) for b in author_bags}
        n_settings = sum(bag_counts.values())
        result["setting_counts"] = bag_counts
        state = wrapper.state
        health = "valid" if state.is_valid() else "INVALID"
        n_errors = len(state.get_errors() or [])
        err_note = f", {n_errors} error(s)" if n_errors else ""
        warn = f", {len(state.warnings)} warning(s)" if state.warnings else ""
        bags_note = ", ".join(f"{b}: {n}" for b, n in bag_counts.items()) or "none"
        active = [
            f"{k}={v}"
            for k, v in (
                ("by_name", by_name),
                ("by_bag", by_bag),
                ("by_category", by_category),
                ("by_dir", by_dir),
            )
            if v
        ]
        scope = f" [{'; '.join(active)}]" if active else ""
        stand_in = (
            " STAND-IN: the node's class cannot be built; only position/label/style edits are saved."
            if wrapper.is_stand_in
            else ""
        )
        result["summary"] = (
            f"{wrapper.node_id} ({wrapper.registry_key}): "
            f"{len(node.ports)} port(s), {n_settings} setting(s) in {len(author_bags)} bag(s) "
            f"({bags_note}) — {health}{err_note}{warn}.{stand_in} "
            f"Returned: {', '.join(sections)} at data='{data}'{scope}."
        )
        return result


@farmhand(
    label="Add node",
    description=(
        "Add a node by registry key. Call haybale-studio_describe_component first to learn its ports."
    ),
    instructions="Add a node instance to an open graph by registry_key, at an optional (x, y) "
    "canvas position (defaults near the origin). Call haybale-studio_describe_component or "
    "haybale-studio_list_components first to find a valid registry_key. Opens one undo fence and "
    "broadcasts to open studio UIs. Follow up with haybale-graph-editor_inspect_node to see the new "
    "node's ports/settings before wiring or setting them.",
    registry_id="add_node",
    annotations=_MUTATING,
)
class GraphEditorAddNodeTool(Farmhand):
    async def run(
        self,
        ctx: FarmhandContext,
        binding_id: str,
        registry_key: str,
        x: float = 3750.0,
        y: float = 3750.0,
    ) -> dict:
        editor = _editor(ctx, binding_id)
        ctx.fence(editor)
        wrapper = editor.create_wrapper(registry_key, (x, y))
        if wrapper is None:
            raise FarmhandError(
                "add_node_failed",
                f"Could not add node '{registry_key}'.",
                ids={"registry_key": registry_key},
                help="Run haybale-studio_list_components with kind=node to confirm the registry_key exists.",
            )
        ctx.broadcast(GraphDataMutated())
        return {
            "summary": f"Added {wrapper.node_id}.",
            "node_id": wrapper.node_id,
            "help": (
                f"Run haybale-graph-editor_inspect_node binding_id={binding_id!r} "
                f"node_id={wrapper.node_id!r} get=['ports','settings'] to see what to wire or set, "
                f"then haybale-graph-editor_connect."
            ),
        }


@farmhand(
    label="Connect",
    description="Connect an outlet to an inlet.",
    instructions="Create an edge from one node's outlet to another node's inlet, by exact pin "
    "id. Use haybale-graph-editor_inspect_node get=['ports'] on both endpoints first to find valid pin "
    "ids and confirm type compatibility — a bad id or an incompatible pair raises "
    "connect_failed. Opens one undo fence and broadcasts to open studio UIs on success.",
    registry_id="connect",
    annotations=_MUTATING,
)
class GraphEditorConnectTool(Farmhand):
    async def run(
        self,
        ctx: FarmhandContext,
        binding_id: str,
        source_node_id: str,
        outlet: str,
        sink_node_id: str,
        inlet: str,
    ) -> dict:
        editor = _editor(ctx, binding_id)
        source = _node(editor, source_node_id)
        sink = _node(editor, sink_node_id)
        # The graph keeps an edge to a missing pin (it fails validation), so check the pins here.
        pins_exist = outlet in source.node.ports and inlet in sink.node.ports
        connected = False
        if pins_exist:
            ctx.fence(editor)
            connected = editor.create_edge(source_node_id, outlet, sink_node_id, inlet)
        if not connected:
            raise FarmhandError(
                "connect_failed",
                f"Could not connect {source_node_id}:{outlet} -> {sink_node_id}:{inlet} "
                f"(check the pin ids and type compatibility, and that no edge already links "
                f"these two pins in either direction).",
                help=(
                    f"Run haybale-graph-editor_inspect_node node_id={source_node_id!r} get=['ports'] "
                    f"(and for {sink_node_id!r}) to see valid pin ids and their types."
                ),
                ids={
                    "source_node_id": source_node_id,
                    "outlet": outlet,
                    "sink_node_id": sink_node_id,
                    "inlet": inlet,
                },
            )
        ctx.broadcast(GraphDataMutated())
        return {"summary": f"Connected {source_node_id}:{outlet} -> {sink_node_id}:{inlet}."}


@farmhand(
    label="Remove elements",
    description="Remove nodes and/or edges (also the way to disconnect).",
    instructions="Remove nodes and/or edges from an open graph by id, in one call — pass "
    "nodes=[...] and/or edges=[...] (either or both, each defaults to empty). This is also how "
    "to disconnect two nodes: pass the edge_id under edges=. Removing a node also removes its "
    "own edges. Opens one undo fence and broadcasts to open studio UIs on success.",
    registry_id="remove_elements",
    annotations=_MUTATING,
)
class GraphEditorRemoveElementsTool(Farmhand):
    async def run(
        self,
        ctx: FarmhandContext,
        binding_id: str,
        # B006: this tool has no input_schema_override, so the signature
        # IS the published MCP schema: `[]` derives `"default": []`, while
        # `None` would derive `"default": null` and change the tool contract.
        # Both lists are read-only below, so the shared-default trap is inert.
        nodes: list[str] = [],  # noqa: B006
        edges: list[str] = [],  # noqa: B006
    ) -> dict:
        editor = _editor(ctx, binding_id)
        ctx.fence(editor)
        ok = editor.remove_elements(nodes, edges)
        if not ok:
            raise FarmhandError(
                "remove_failed",
                "Could not remove the given elements — re-check the node/edge id lists.",
                ids={"nodes": ",".join(nodes), "edges": ",".join(edges)},
            )
        ctx.broadcast(GraphDataMutated())
        return {"summary": f"Removed {len(nodes)} nodes, {len(edges)} edges."}


@farmhand(
    label="Move nodes",
    description="Move nodes to absolute positions ({node_id: {x, y}}).",
    instructions="Move one or more nodes to absolute canvas positions in a single call: "
    "positions={node_id: {x, y}, ...}. Positions are absolute, not deltas — read current "
    "positions with haybale-graph-editor_query_graph first if you need a relative move. Opens one undo "
    "fence and broadcasts to open studio UIs on success.",
    registry_id="move_nodes",
    annotations=_MUTATING,
)
class GraphEditorMoveNodesTool(Farmhand):
    async def run(self, ctx: FarmhandContext, binding_id: str, positions: dict) -> dict:
        editor = _editor(ctx, binding_id)
        ctx.fence(editor)
        ok = editor.move_nodes_to(positions)
        if not ok:
            raise FarmhandError("move_failed", "Could not move the given nodes.")
        ctx.broadcast(GraphDataMutated())
        return {"summary": f"Moved {len(positions)} nodes."}


@farmhand(
    label="Arrange",
    description="Auto-layout the flow of nodes, a node's downstream or upstream nodes, or the whole graph.",
    instructions="Lay out nodes in layers along the graph's layout direction, as one undo step. "
    "scope='flow' (every node connected to node_id by any edge), 'downstream' or 'upstream' (nodes "
    "reached along edges from / into node_id) keeps node_id where it is and places the rest around "
    "it. scope='flow' also takes node_ids=[...] instead: every flow those nodes touch, one band per "
    "unconnected part, centred where the nodes were. scope='all' lays out the whole graph the same "
    "way (no node needed). Locked nodes never move. Nodes outside the scope are not avoided. Sizes "
    "are the cards' last rendered sizes; a node never shown in a studio counts as 200x200. Gap "
    "sizes come from the user's Arrange settings.",
    registry_id="arrange",
    annotations=_MUTATING,
)
class GraphEditorArrangeTool(Farmhand):
    async def run(
        self,
        ctx: FarmhandContext,
        binding_id: str,
        scope: str = "all",
        node_id: str | None = None,
        node_ids: list[str] | None = None,
    ) -> dict:
        try:
            arrange_scope = ArrangeScope(scope)
        except ValueError:
            raise FarmhandError(
                "bad_scope",
                f"Unknown scope '{scope}'.",
                help="Use one of: " + ", ".join(s.value for s in ArrangeScope) + ".",
            ) from None
        editor = _editor(ctx, binding_id)
        starts = [*([node_id] if node_id is not None else []), *(node_ids or [])]
        if arrange_scope is not ArrangeScope.ALL:
            if not starts:
                raise FarmhandError(
                    "node_required",
                    f"Scope '{scope}' needs a node_id.",
                    help="Pass the start node's id, or use scope='all'.",
                )
            if len(set(starts)) > 1 and arrange_scope is not ArrangeScope.FLOW:
                raise FarmhandError(
                    "one_start_node",
                    f"Scope '{scope}' takes one start node, got {len(set(starts))}.",
                    help="Pass a single node_id, or use scope='flow' for several nodes.",
                )
            for start in starts:
                _node(editor, start)
        ctx.fence(editor)
        positions = arrange_layout(editor.graph, arrange_scope, starts, ArrangeGaps.from_settings())
        if not positions:
            return {"summary": "Moved 0 nodes.", "moved": 0}
        if not editor.move_nodes_to(positions):
            raise FarmhandError("arrange_failed", "Could not move the arranged nodes.")
        ctx.broadcast(GraphDataMutated())
        return {"summary": f"Moved {len(positions)} nodes.", "moved": len(positions)}


def _read_property(node, name: str):
    """Read *name* the way SetPropertyAction resolves it: port first, then bags.

    Returns ``(found, value)``. Used to verify a write actually landed — the
    settings write path rejects a value failing its validator SILENTLY
    (``setting.__set__`` returns early), so the action reports success either
    way and only a read-back can tell them apart. A port reads its own value, the slot
    the write targets, even while an edge's value stands in front of it.
    """
    if name in node.ports:
        return True, node.ports[name].data.get_own_value()
    for accessor in type(node)._settings_bags:
        bag = getattr(node, accessor)
        if name in type(bag)._settings_descriptors():
            return True, getattr(bag, name)
    return False, None


def _requested(node, name: str, value: Any) -> Any:
    """Return *value* as port *name* of *node* stores it; as given for a setting or a rejected value."""
    port = node.ports.get(name)
    if port is None:
        return value
    try:
        return port.data.as_stored(value)
    except (TypeError, ValueError):
        return value


@farmhand(
    label="Set property",
    description="Set a node property (port value or settings field) by name. Undo-recorded.",
    instructions="Set a node property (port value or settings field) by name. Undo-recorded. "
    "'name' resolves to a port id first, then a settings field — use the exact 'name' from a "
    "haybale-graph-editor_inspect_node row. The write is verified by reading the value back: a value "
    "rejected by the field's validator raises set_rejected rather than reporting a success that "
    "did not happen. Note min/max are UI hints only and are NOT enforced — an out-of-range write "
    "succeeds, so respect the bounds inspect_node reports. A port that holds no own value "
    "(a pooled inlet or an ADD slot) raises no_own_value: wire an edge to feed it instead.",
    registry_id="set_property",
    annotations=_MUTATING,
)
class GraphEditorSetPropertyTool(Farmhand):
    async def run(
        self, ctx: FarmhandContext, binding_id: str, node_id: str, name: str, value: Any = None
    ) -> dict:
        editor = _editor(ctx, binding_id)
        ctx.fence(editor)
        port = _node(editor, node_id).node.ports.get(name)
        if port is not None and not port.data.accepts_own_value():
            raise FarmhandError(
                "no_own_value",
                f"Port '{name}' on node '{node_id}' holds no own value: its value comes only from "
                f"its edges (a pooled inlet or an ADD slot).",
                ids={"node_id": node_id, "name": name},
                help=f"Wire an edge into '{name}' with haybale-graph-editor_connect instead of setting it.",
            )
        ok = editor.set_property(node_id, name, value)
        if not ok:
            raise FarmhandError(
                "set_property_failed",
                f"Could not set '{name}' on node '{node_id}' (unknown property).",
                ids={"node_id": node_id, "name": name},
                help=(
                    f"Run haybale-graph-editor_inspect_node node_id={node_id!r} get=['ports','settings'] "
                    f"to see the writable property names."
                ),
            )
        # Post-condition check: is the field now what was asked for? Writing a
        # value the field already held is a legitimate no-op and still passes,
        # because the read-back equals the request either way.
        node = _node(editor, node_id).node
        found, actual = _read_property(node, name)
        if found and actual != _requested(node, name, value):
            raise FarmhandError(
                "set_rejected",
                f"Write to '{name}' on '{node_id}' did not take: requested {value!r}, "
                f"value is still {actual!r}. The field's validator rejected it (the framework "
                f"drops such writes silently).",
                ids={"node_id": node_id, "name": name},
                help=(
                    f"Run haybale-graph-editor_inspect_node node_id={node_id!r} get=['settings'] "
                    f"to see the field's type and constraints."
                ),
            )
        ctx.broadcast(GraphDataMutated())
        return {"summary": f"Set '{name}' on {node_id} to {actual!r}."}


@farmhand(
    label="Operate widget",
    description="Change the value of a widget that is shown on a node card. Not undo-recorded.",
    instructions="Change the value of a port whose widget is shown on its node card, the same "
    "change a person makes by using that widget. Use the exact port id from a "
    "haybale-graph-editor_inspect_node row. A port with no widget, a hidden widget, or an inlet fed by "
    "an edge raises not_operable, and so does a port marked as needing edit access to change. "
    "A port inside a closed fold can be set; the fold stays closed, and its card shows the value "
    "once the fold is open. "
    "The write is verified by reading the value back: a value the port rejects raises "
    "set_rejected. Like a widget edit it is not undo-recorded, and it marks "
    "the graph as unsaved only when the value changed.",
    registry_id="operate",
    annotations=_MUTATING,
    requires=AccessTier.OPERATE,
)
class GraphEditorOperateTool(Farmhand):
    async def run(
        self, ctx: FarmhandContext, binding_id: str, node_id: str, port_id: str, value: Any = None
    ) -> dict:
        editor = _editor(ctx, binding_id)
        wrapper = _node(editor, node_id)
        port = wrapper.node.ports.get(port_id)
        if port is not None and port.widget_key and not port.operable:
            raise FarmhandError(
                "not_operable",
                f"Port '{port_id}' on node '{node_id}' needs edit access to change, so it cannot be "
                f"operated.",
                ids={"node_id": node_id, "port_id": port_id},
                help=f"Change it with haybale-graph-editor_set_property node_id={node_id!r} "
                f"name={port_id!r}, which needs edit access and records an undo step.",
            )
        if (
            port is None
            or not port.widget_key
            or not port.should_show_widget()
            or not port.data.accepts_own_value()
            or port.data.has_linked_value()
        ):
            raise FarmhandError(
                "not_operable",
                f"Port '{port_id}' on node '{node_id}' has no widget shown on its card, so it "
                f"cannot be operated.",
                ids={"node_id": node_id, "port_id": port_id},
                help=(
                    f"Run haybale-graph-editor_inspect_node node_id={node_id!r} get=['ports'] to see "
                    "the ports."
                ),
            )
        # Agents have no level and no lock: the route's mode is a constant OPERATE.
        if not EditRoute(lambda: editor, lambda: LevelMode.OPERATE).set_port(
            node_id, port_id, value, minimum=LevelMode.OPERATE
        ):
            raise FarmhandError(
                "operate_refused",
                f"The edit route refused the write to '{port_id}' on '{node_id}'; nothing changed.",
                ids={"node_id": node_id, "port_id": port_id},
                help=(
                    f"Run haybale-graph-editor_inspect_node node_id={node_id!r} get=['ports'] to see "
                    "the ports."
                ),
            )
        actual = port.data.get_own_value()
        if actual != _requested(wrapper.node, port_id, value):
            raise FarmhandError(
                "set_rejected",
                f"Write to '{port_id}' on '{node_id}' did not take: requested {value!r}, "
                f"value is still {actual!r}. The port's validator rejected it.",
                ids={"node_id": node_id, "port_id": port_id},
                help=(
                    f"Run haybale-graph-editor_inspect_node node_id={node_id!r} get=['ports'] for the "
                    "port's type."
                ),
            )
        ctx.broadcast(GraphDataMutated())
        return {"summary": f"Set '{port_id}' on {node_id} to {actual!r}."}


@farmhand(
    label="Promote setting",
    description="Promote a settings field to a data port. One undo step.",
    instructions="Promote a settings field to a live data port, so it can be wired instead of "
    "just set directly. accessor is the settings-bag accessor (e.g. 'depth') and field the "
    "field name within it — both come from a haybale-graph-editor_inspect_node settings row. direction "
    "is one of inlet/outlet/config (default inlet); an invalid direction raises bad_direction, "
    "and a field that can't be promoted raises not_promotable. One undo step on the shared "
    "undo timeline.",
    registry_id="promote_setting",
    annotations=_MUTATING,
)
class GraphEditorPromoteSettingTool(Farmhand):
    async def run(
        self,
        ctx: FarmhandContext,
        binding_id: str,
        node_id: str,
        accessor: str,
        field: str,
        direction: str = "inlet",
    ) -> dict:
        editor = _editor(ctx, binding_id)
        try:
            port_type = PortType[direction.upper()]
        except KeyError as exc:
            raise FarmhandError(
                "bad_direction",
                f"direction must be one of inlet/outlet/config; got '{direction}'.",
                ids={"direction": direction},
            ) from exc
        _node(editor, node_id)
        ctx.fence(editor)
        if not editor.promote_setting(node_id, accessor, field, port_type):
            raise FarmhandError(
                "not_promotable",
                f"Cannot promote {accessor}.{field} on node '{node_id}' as {direction}: the field is "
                f"unknown, or its settings do not allow that direction.",
                ids={"node_id": node_id, "field": field},
                help=(
                    f"Run haybale-graph-editor_inspect_node node_id={node_id!r} get=['settings'] for "
                    "the fields."
                ),
            )
        ctx.broadcast(GraphDataMutated())
        return {"summary": f"Promoted {accessor}.{field} on {node_id} as {direction}."}


@farmhand(
    label="Demote setting",
    description="Remove a promoted port, returning the field to a plain setting. One undo step.",
    instructions="Reverse haybale-graph-editor_promote_setting: remove a promoted port by its port_id, "
    "returning the underlying field to a plain (non-port) setting. Any edges on that port are "
    "removed along with it. One undo step. Broadcasts to open studio UIs on success.",
    registry_id="demote_setting",
    annotations=_MUTATING,
)
class GraphEditorDemoteSettingTool(Farmhand):
    async def run(self, ctx: FarmhandContext, binding_id: str, node_id: str, port_id: str) -> dict:
        editor = _editor(ctx, binding_id)
        _node(editor, node_id)
        ctx.fence(editor)
        if not editor.remove_port(node_id, port_id):
            raise FarmhandError(
                "demote_failed",
                f"Cannot demote port '{port_id}' on node '{node_id}': the port is unknown or was "
                f"declared by the node's author, not promoted.",
                ids={"node_id": node_id, "port_id": port_id},
                help=(
                    f"Run haybale-graph-editor_inspect_node node_id={node_id!r} get=['ports'] to see "
                    "the ports."
                ),
            )
        ctx.broadcast(GraphDataMutated())
        return {"summary": f"Demoted port {port_id} on {node_id}."}


@farmhand(
    label="Undo",
    description="Undo the last change on this graph's SHARED human+agent timeline.",
    instructions="Undo the last change on this graph's undo timeline — SHARED between the human "
    "editing in the studio UI and any agent calling these tools, so this can undo a change "
    "either one made. Returns performed=false with no error when there is nothing to undo. "
    "Broadcasts to open studio UIs only when a change was actually undone.",
    registry_id="undo",
    annotations=_MUTATING,
)
class GraphEditorUndoTool(Farmhand):
    async def run(self, ctx: FarmhandContext, binding_id: str) -> dict:
        editor = _editor(ctx, binding_id)
        performed = editor.undo()
        if performed:
            ctx.broadcast(GraphDataMutated())
        return {
            "summary": f"Undo {'performed' if performed else 'nothing to undo'}.",
            "performed": performed,
        }


@farmhand(
    label="Redo",
    description="Redo the last undone change on this graph's SHARED human+agent timeline.",
    instructions="Redo the last undone change on this graph's undo timeline — SHARED between "
    "the human editing in the studio UI and any agent calling these tools. Returns "
    "performed=false with no error when there is nothing to redo. Broadcasts to open studio "
    "UIs only when a change was actually redone.",
    registry_id="redo",
    annotations=_MUTATING,
)
class GraphEditorRedoTool(Farmhand):
    async def run(self, ctx: FarmhandContext, binding_id: str) -> dict:
        editor = _editor(ctx, binding_id)
        performed = editor.redo()
        if performed:
            ctx.broadcast(GraphDataMutated())
        return {
            "summary": f"Redo {'performed' if performed else 'nothing to redo'}.",
            "performed": performed,
        }


@farmhand(
    label="Previous setup",
    description="Apply or dismiss the previous setup nodes kept through a hot reload. One undo step.",
    instructions="A hot reload rebuilds every node of the reloaded class from its new code; a node "
    "whose setup that changed keeps its previous setup and lists a 'previous_setup' warning in "
    "haybale-graph-editor_inspect_node (and a WARNING in haybale-studio_get_errors). action='apply' "
    "rebuilds the "
    "nodes from their previous setup, keeping where they are; action='dismiss' drops it. Every "
    "node in node_ids must hold one, or nothing changes and no_previous_setup is raised; an "
    "unknown action raises bad_action. One undo step on the shared undo timeline.",
    registry_id="previous_setup",
    annotations=_MUTATING,
)
class GraphEditorPreviousSetupTool(Farmhand):
    async def run(self, ctx: FarmhandContext, binding_id: str, node_ids: list[str], action: str) -> dict:
        if action not in ("apply", "dismiss"):
            raise FarmhandError(
                "bad_action",
                f"Unknown action '{action}'.",
                ids={"action": action},
                help="Pass action='apply' or action='dismiss'.",
            )
        editor = _editor(ctx, binding_id)
        ctx.fence(editor)
        verb = editor.apply_previous_setup if action == "apply" else editor.dismiss_previous_setup
        if not verb(list(node_ids)):
            raise FarmhandError(
                "no_previous_setup",
                f"Not every node in {node_ids} holds a previous setup; nothing changed.",
                ids={"node_ids": ", ".join(node_ids)},
                help=(
                    "Run haybale-graph-editor_inspect_node; a node holding one lists a 'previous_setup' "
                    "warning."
                ),
            )
        ctx.broadcast(GraphDataMutated())
        done = "Applied" if action == "apply" else "Dismissed"
        return {"summary": f"{done} the previous setup of {len(node_ids)} node(s)."}


@farmhand(
    label="Set graph metadata",
    description="Set a graph's document metadata (label, description, author, version). One undo step.",
    instructions="Set one or more of a graph's document metadata fields — label (free-text "
    "title), description (what the graph is for), author, version (the author's own version "
    "string, NOT the file format version). Omitted fields are left alone; pass several at once "
    "when describing a graph you just built. Read the current values from "
    "haybale-graph-editor_query_graph's 'metadata' key. One undo step; it marks the graph "
    "unsaved, and a later save persists it.",
    registry_id="set_metadata",
    annotations=_MUTATING,
)
class GraphEditorSetMetadataTool(Farmhand):
    async def run(
        self,
        ctx: FarmhandContext,
        binding_id: str,
        label: str | None = None,
        description: str | None = None,
        author: str | None = None,
        version: str | None = None,
    ) -> dict:
        # Closed kwarg set, unlike set_property which resolves `name` against
        # ports and bags: unknown fields are impossible by signature, and the
        # read-only stamps (filestem/created_at/modified_at) plus the transient
        # graph_id are structurally unreachable.
        editor = _editor(ctx, binding_id)
        graph = editor.graph
        requested = {
            "label": label,
            "description": description,
            "author": author,
            "version": version,
        }
        writes = {field: value for field, value in requested.items() if value is not None}
        if not writes:
            raise FarmhandError(
                "no_fields_given",
                "No metadata fields supplied.",
                ids={"binding_id": binding_id},
                help=(
                    f"Pass at least one of {', '.join(_META_FIELDS)}, e.g. "
                    f"haybale-graph-editor_set_metadata binding_id={binding_id!r} description='...'."
                ),
            )

        ctx.fence(editor)
        owner = SettingOwner("graph", "meta")
        for field, value in writes.items():
            editor.set_setting(owner, field, value)

        # Post-condition check. Load-bearing for a settings bag: a
        # validator-rejected write is dropped SILENTLY, so only a read-back
        # distinguishes "took" from "vanished".
        for field, value in writes.items():
            actual = getattr(graph.meta, field)
            if actual != value:
                raise FarmhandError(
                    "set_rejected",
                    f"Write to metadata '{field}' did not take: requested {value!r}, "
                    f"value is still {actual!r}. The field's validator rejected it "
                    f"(the framework drops such writes silently).",
                    ids={"binding_id": binding_id, "field": field},
                    help="Metadata fields are free-text strings; check the value's type.",
                )

        ctx.broadcast(GraphDataMutated())
        return {
            "summary": f"Set {', '.join(sorted(writes))} on {binding_id}.",
            "metadata": _metadata_row(graph),
            "help": (
                "The graph is marked unsaved — run haybale-haystack_save_graph "
                f"binding_id={binding_id!r} to persist it."
            ),
        }
