"""haybale-graph-editor_* tools over the real MCP server; includes the one-call-one-undo-fence contract."""

from __future__ import annotations

import pytest

from haywire.core.edge.arrow_heads import DEFAULT_HEAD_SIZE
from tests.farmhand.conftest import call_tool_json

pytestmark = pytest.mark.integration

NODE_KEY = "haybale-example:node:MathOperationNode"  # a registered node with FLOAT data inlets
CALLBACK_NODE_KEY = "haybale-testing:node:EdgeLinkProbeNode"  # has callback_outlet + callback_inlet


@pytest.fixture(autouse=True)
def _restore_new_counter():
    """haybale-haystack_create_graph increments the persistent HaystackSettings.new_counter
    on the ambient registry; restore it so settings tests keep their default.
    """
    from haybale_haystack.settings.haystack_settings import HaystackSettings

    before = HaystackSettings().new_counter
    yield
    HaystackSettings().new_counter = before


def _call(farmhand_call, tool: str, args: dict):
    async def scenario(session, init):
        return await session.call_tool(tool, args)

    return farmhand_call(scenario)


def _new_graph(farmhand_call) -> str:
    return call_tool_json(_call(farmhand_call, "haybale-haystack_create_graph", {}))["binding_id"]


def _close(farmhand_call, bid) -> None:
    _call(farmhand_call, "haybale-haystack_close_graph", {"binding_id": bid})


def test_add_query_remove(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        node_id = call_tool_json(
            _call(
                farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY}
            )
        )["node_id"]
        query = call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))
        assert any(n["node_id"] == node_id for n in query["nodes"])
        assert query["total"] == 1
        _call(farmhand_call, "haybale-graph-editor_remove_elements", {"binding_id": bid, "nodes": [node_id]})
        after = call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))
        assert after["total"] == 0
    finally:
        _close(farmhand_call, bid)


def test_query_detail_adds_port_setup_fields(farmhand_call):
    """detail=true enriches each port with its setup; default stays 3-field."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = call_tool_json(
            _call(
                farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY}
            )
        )["node_id"]

        # Default call: only the three base fields, no detail keys leaked.
        plain = call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))
        plain_node = next(n for n in plain["nodes"] if n["node_id"] == node_id)
        for port in plain_node["ports"]:
            assert set(port) == {"id", "direction", "wire_type", "role"}

        # detail=true: the tier-1/2 setup fields are present and typed sensibly.
        detailed = call_tool_json(
            _call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid, "detail": True})
        )
        node = next(n for n in detailed["nodes"] if n["node_id"] == node_id)
        detail_keys = {
            "data_type",
            "takes_many_links",
            "is_linked",
            "link_count",
            "use_mode",
            "promoted",
            "has_widget",
            "is_linked_lazy",
        }
        inlet = next(p for p in node["ports"] if p["direction"] == "inlet")
        assert detail_keys <= set(inlet)
        # A freshly added node has no edges: nothing linked anywhere.
        assert inlet["is_linked"] is False
        assert inlet["link_count"] == 0
        assert inlet["promoted"] is False
        # A concrete data type resolves to a registry key (not None) on data ports.
        data_port = next(p for p in node["ports"] if p["role"] == "dependent")
        assert isinstance(data_port["data_type"], str)
        assert ":" in data_port["data_type"]
    finally:
        _close(farmhand_call, bid)


def test_query_labels_callback_ports_and_edges(farmhand_call):
    """Callback ports carry role 'immediate'; the edge between them has role 'immediate'."""
    bid = _new_graph(farmhand_call)
    try:
        src = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_add_node",
                {"binding_id": bid, "registry_key": CALLBACK_NODE_KEY},
            )
        )["node_id"]
        sink = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_add_node",
                {"binding_id": bid, "registry_key": CALLBACK_NODE_KEY},
            )
        )["node_id"]
        _call(
            farmhand_call,
            "haybale-graph-editor_connect",
            {
                "binding_id": bid,
                "source_node_id": src,
                "outlet": "callback_outlet",
                "sink_node_id": sink,
                "inlet": "callback_inlet",
            },
        )

        graph = call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))

        # The edge is self-labeled — no port join needed to classify it.
        cb_edges = [e for e in graph["edges"] if e["role"] == "immediate"]
        assert len(cb_edges) == 1
        assert cb_edges[0]["outlet"] == "callback_outlet"
        assert cb_edges[0]["inlet"] == "callback_inlet"

        # And the ports themselves report role='immediate'.
        src_node = next(n for n in graph["nodes"] if n["node_id"] == src)
        outlet = next(p for p in src_node["ports"] if p["id"] == "callback_outlet")
        assert outlet["role"] == "immediate"
    finally:
        _close(farmhand_call, bid)


def test_query_edge_detail_reports_health_and_adapter_chain(farmhand_call):
    """detail=true enriches edges with health + the built adapter chain.

    Connecting TEST_BOOL -> TEST_FLOAT forces a two-hop coercion, so the edge's
    adapter_chain is the ordered list of the adapters the framework inserted.
    """
    bid = _new_graph(farmhand_call)
    try:
        a = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_add_node",
                {"binding_id": bid, "registry_key": CALLBACK_NODE_KEY},
            )
        )["node_id"]
        b = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_add_node",
                {"binding_id": bid, "registry_key": CALLBACK_NODE_KEY},
            )
        )["node_id"]
        # bool_outlet (TEST_BOOL) -> float_inlet (TEST_FLOAT): needs BoolToInt + IntToFloat.
        _call(
            farmhand_call,
            "haybale-graph-editor_connect",
            {
                "binding_id": bid,
                "source_node_id": a,
                "outlet": "bool_outlet",
                "sink_node_id": b,
                "inlet": "float_inlet",
            },
        )

        # Default edges: no detail keys.
        plain = call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))
        assert set(plain["edges"][0]) == {
            "edge_id",
            "source_node",
            "outlet",
            "sink_node",
            "inlet",
            "wire_type",
            "role",
        }

        detailed = call_tool_json(
            _call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid, "detail": True})
        )
        edge = detailed["edges"][0]
        assert edge["is_functional"] is True
        assert edge["is_linked"] is True
        assert edge["error"] is None
        assert edge["has_adapters"] is True
        assert edge["adapter_chain"] == [
            "haybale-testing:adapter:BoolToIntAdapter",
            "haybale-testing:adapter:IntToFloatAdapter",
        ]
        assert edge["style"] is None, "a computed edge has no style"
    finally:
        _close(farmhand_call, bid)


def test_query_edge_detail_reports_an_annotation_edges_style(farmhand_call):
    """F24: a styled edge reports its look, the bag's defaults included."""
    from haywire.barn.builtin.nodes.annotation import AnnotationNode

    key = AnnotationNode.class_identity.registry_key
    bid = _new_graph(farmhand_call)
    try:
        a, b = (
            call_tool_json(
                _call(
                    farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": key}
                )
            )["node_id"]
            for _ in range(2)
        )
        _call(
            farmhand_call,
            "haybale-graph-editor_connect",
            {
                "binding_id": bid,
                "source_node_id": a,
                "outlet": "right_0",
                "sink_node_id": b,
                "inlet": "left_0",
            },
        )
        detailed = call_tool_json(
            _call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid, "detail": True})
        )
        (edge,) = detailed["edges"]
        assert edge["role"] == "visual"
        assert edge["style"] == {
            "color": "#8e8e8e",
            "width": 2.0,
            "dash": "solid",
            "arrow_start": "none",
            "arrow_end": "arrow",
            "arrow_start_size": DEFAULT_HEAD_SIZE,
            "arrow_end_size": DEFAULT_HEAD_SIZE,
        }
    finally:
        _close(farmhand_call, bid)


def test_one_tool_call_is_one_undo_gesture(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        _call(farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY})
        _call(farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY})
        assert (
            call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))[
                "total"
            ]
            == 2
        )
        undo = call_tool_json(_call(farmhand_call, "haybale-graph-editor_undo", {"binding_id": bid}))
        assert undo["performed"] is True
        # exactly ONE call reverted, not both:
        assert (
            call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))[
                "total"
            ]
            == 1
        )
    finally:
        _close(farmhand_call, bid)


def test_set_property_and_undo(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        node_id = call_tool_json(
            _call(
                farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY}
            )
        )["node_id"]
        node = next(
            n
            for n in call_tool_json(
                _call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid})
            )["nodes"]
            if n["node_id"] == node_id
        )
        inlet = next(p["id"] for p in node["ports"] if p["direction"] == "inlet")
        _call(
            farmhand_call,
            "haybale-graph-editor_set_property",
            {"binding_id": bid, "node_id": node_id, "name": inlet, "value": 7.0},
        )
        undo = call_tool_json(_call(farmhand_call, "haybale-graph-editor_undo", {"binding_id": bid}))
        assert undo["performed"] is True
    finally:
        _close(farmhand_call, bid)


def test_connect_failure_is_stable_error(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        result = _call(
            farmhand_call,
            "haybale-graph-editor_connect",
            {
                "binding_id": bid,
                "source_node_id": "ghost",
                "outlet": "out",
                "sink_node_id": "ghost2",
                "inlet": "in",
            },
        )
        assert result.isError is True
        # Ghost endpoints are caught by the up-front node check.
        assert "[node_not_found]" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


def test_connect_bad_pin_is_connect_failed(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        a = call_tool_json(
            _call(
                farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY}
            )
        )["node_id"]
        b = call_tool_json(
            _call(
                farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY}
            )
        )["node_id"]
        result = _call(
            farmhand_call,
            "haybale-graph-editor_connect",
            {
                "binding_id": bid,
                "source_node_id": a,
                "outlet": "no_such_outlet",
                "sink_node_id": b,
                "inlet": "no_such_inlet",
            },
        )
        assert result.isError is True
        assert "[connect_failed]" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


def test_connect_bad_inlet_is_connect_failed(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        a = call_tool_json(
            _call(
                farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY}
            )
        )["node_id"]
        b = call_tool_json(
            _call(
                farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY}
            )
        )["node_id"]
        result = _call(
            farmhand_call,
            "haybale-graph-editor_connect",
            {
                "binding_id": bid,
                "source_node_id": a,
                "outlet": "out",
                "sink_node_id": b,
                "inlet": "no_such_inlet",
            },
        )
        assert result.isError is True
        assert "[connect_failed]" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


def test_unknown_graph_is_stable_error(farmhand_call):
    result = _call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": "__nope__"})
    assert result.isError is True
    assert "[graph_not_found]" in result.content[0].text


# ---------------------------------------------------------------------------
# haybale-graph-editor_inspect_node
# ---------------------------------------------------------------------------

SETTINGS_NODE_KEY = "haybale-testing:node:SettingsProbeNode"  # exercises every setting() flavour


def _inspect(farmhand_call, bid, node_id, get, **kwargs):
    args = {"binding_id": bid, "node_id": node_id, "get": get}
    args.update(kwargs)
    return call_tool_json(_call(farmhand_call, "haybale-graph-editor_inspect_node", args))


def _settings_by_name(result, section: str = "settings") -> dict:
    """Flatten the settings section to {name: row}, at any data depth.

    The section is nested {bag: {category: [rows]}} at data='info' and
    {bag: [rows]} deeper.
    """
    rows = []
    for per_bag in result[section].values():
        if isinstance(per_bag, dict):  # info depth: category -> rows
            for group in per_bag.values():
                rows.extend(group)
        else:
            rows.extend(per_bag)
    return {r["name"]: r for r in rows}


def _add(farmhand_call, bid, key=SETTINGS_NODE_KEY) -> str:
    return call_tool_json(
        _call(farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": key})
    )["node_id"]


def test_inspect_summary_only_returns_no_sections(farmhand_call):
    """get=['summary'] is the cheap survey: a summary, and no row payload at all."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _inspect(farmhand_call, bid, node_id, ["summary"])
        assert "summary" in result
        assert SETTINGS_NODE_KEY in result["summary"]
        # None of the row sections leak into a summary-only call.
        for section in ("ports", "settings", "props", "state"):
            assert section not in result
    finally:
        _close(farmhand_call, bid)


def test_inspect_summary_always_present(farmhand_call):
    """The canon requires a summary on every result — even when not named in get."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _inspect(farmhand_call, bid, node_id, ["ports"])
        assert result["summary"]
        assert "ports" in result
    finally:
        _close(farmhand_call, bid)


def test_inspect_settings_excludes_props(farmhand_call):
    """`props` IS a settings bag, so it must be filtered out of the settings section."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _inspect(farmhand_call, bid, node_id, ["settings", "props"], data="value")
        # Bag is the outer key, so the split is structural rather than inferred.
        assert set(result["settings"]) == {"example"}
        assert set(result["props"]) == {"props"}
    finally:
        _close(farmhand_call, bid)


def test_inspect_info_is_the_default_and_carries_no_values(farmhand_call):
    """data='info' is the cheap orientation step: authoring intent, no values."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _inspect(farmhand_call, bid, node_id, ["settings"])  # no data= -> info
        # Nested bag -> category -> rows; SettingsProbeNode has one author bag.
        assert set(result["settings"]) == {"example"}
        assert set(result["settings"]["example"]) >= {"type", "stored", "mirrors", "validator"}

        rows = _settings_by_name(result)
        row = rows["example_int"]
        assert row["label"] == "Example Int"
        assert row["description"] == "An example integer setting"
        # No values or constraints at this depth — that is the whole point.
        for key in ("value", "is_set", "default", "min", "max", "type"):
            assert key not in row, key
    finally:
        _close(farmhand_call, bid)


def test_inspect_data_value_carries_value_opinion(farmhand_call):
    """data='value' answers 'what is it set to' without the writable schema."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        rows = _settings_by_name(_inspect(farmhand_call, bid, node_id, ["settings"], data="value"))
        num = rows["example_int"]
        assert num["accessor"] == "example"  # the promote_setting handle
        assert num["value"] == 3
        assert num["is_set"] is False  # inheriting, not overridden
        assert num["default"] == 3
        # Constraint/schema keys belong to data='all'.
        assert "min" not in num
        assert "type" not in num
        # Descriptions are not repeated once past info — name is the join key.
        assert "description" not in num
    finally:
        _close(farmhand_call, bid)


def test_inspect_data_all_carries_constraints(farmhand_call):
    """data='all' adds everything needed to write the field safely."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        rows = _settings_by_name(_inspect(farmhand_call, bid, node_id, ["settings"], data="all"))

        num = rows["example_int"]
        assert num["type"] == "INT"
        assert num["value"] == 3
        assert num["min"] == 0
        assert num["max"] == 100

        # CHOICES exposes its valid set — the agent cannot guess these.
        assert rows["example_choices"]["options"] == ["fast", "balanced", "quality"]

        # Vec types are list subclasses: native JSON, no lossy str() fallback.
        assert rows["example_vec3f"]["value"] == [1.0, 2.0, 3.0]

        # watch() seeds ui_state=DISABLED; shadow() does not.
        assert rows["intensity_ro"]["ui_state"] == "disabled"
        assert "ui_state" not in rows["intensity"]
        assert rows["intensity"]["mirrors"]
    finally:
        _close(farmhand_call, bid)


def test_inspect_data_all_reports_a_promoted_settings_direction(farmhand_call):
    """A promoted setting carries the direction it is promoted to (#311: it raised instead)."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid, key="haybale-core:node:RunButtonNode")
        rows = _settings_by_name(_inspect(farmhand_call, bid, node_id, ["settings"], data="all"))
        assert rows["run"]["promoted_as"] == "config"
    finally:
        _close(farmhand_call, bid)


def test_inspect_ports_grouped_by_direction(farmhand_call):
    """Ports come back as inlets/outlets/configs — how they are declared and wired."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid, NODE_KEY)
        info = _inspect(farmhand_call, bid, node_id, ["ports"])["ports"]
        assert set(info) <= {"inlets", "outlets", "configs"}
        assert info["inlets"], "MathOperationNode should declare inlets"
        # info depth: authoring intent, no direction key (the group IS the direction).
        first = info["inlets"][0]
        assert "direction" not in first
        assert "data_type" in first
        assert "value" not in first

        deep = _inspect(farmhand_call, bid, node_id, ["ports"], data="value")["ports"]
        inlet = deep["inlets"][0]
        assert inlet["is_linked"] is False
        assert inlet["promoted"] is False
        # value or value_omitted — exactly one is present.
        assert ("value" in inlet) != ("value_omitted" in inlet)
    finally:
        _close(farmhand_call, bid)


def test_inspect_by_name_narrows_to_named_rows(farmhand_call):
    """by_name is the last drill-down step: one field, full detail."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _inspect(farmhand_call, bid, node_id, ["settings"], data="all", by_name=["example_int"])
        rows = _settings_by_name(result)
        assert set(rows) == {"example_int"}
        assert rows["example_int"]["max"] == 100
        assert "unmatched" not in result
    finally:
        _close(farmhand_call, bid)


def test_inspect_by_bag_returns_whole_bag(farmhand_call):
    """by_bag pulls one bag — the slice the per-bag counts point you at."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _inspect(farmhand_call, bid, node_id, ["settings"], by_bag=["example"])
        assert set(result["settings"]) == {"example"}
        assert "unmatched" not in result

        # props is a bag accessor too, so by_bag reaches it.
        props = _inspect(farmhand_call, bid, node_id, ["props"], by_bag=["props"])
        assert set(props["props"]) == {"props"}
    finally:
        _close(farmhand_call, bid)


def test_inspect_by_category_and_bag_are_anded(farmhand_call):
    """Filters AND across axes, OR within one."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        both = _inspect(
            farmhand_call,
            bid,
            node_id,
            ["settings"],
            by_bag=["example"],
            by_category=["validator"],
        )
        # Only the validator category of the example bag survives both axes.
        assert set(both["settings"]["example"]) == {"validator"}
        assert set(_settings_by_name(both)) == {"validated_string", "clamped_positive", "even_int"}
    finally:
        _close(farmhand_call, bid)


def test_inspect_unmatched_is_keyed_by_filter(farmhand_call):
    """A typo must name its own axis, not just appear in a flat list."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _inspect(
            farmhand_call,
            bid,
            node_id,
            ["settings"],
            data="value",
            by_name=["example_int", "no_such_field"],
        )
        assert result["unmatched"] == {"by_name": ["no_such_field"]}
        # The matched row still comes back — one typo does not void the call.
        assert set(_settings_by_name(result)) == {"example_int"}

        bad_bag = _inspect(farmhand_call, bid, node_id, ["settings"], by_bag=["nope"])
        assert bad_bag["unmatched"] == {"by_bag": ["nope"]}
    finally:
        _close(farmhand_call, bid)


def test_inspect_by_name_applies_to_ports(farmhand_call):
    """One name namespace across sections, matching how set_property resolves."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid, NODE_KEY)
        all_ports = _inspect(farmhand_call, bid, node_id, ["ports"])["ports"]
        target = all_ports["inlets"][0]["name"]

        result = _inspect(farmhand_call, bid, node_id, ["ports"], by_name=[target])
        names = [r["name"] for group in result["ports"].values() for r in group]
        assert names == [target]
    finally:
        _close(farmhand_call, bid)


def test_inspect_by_dir_narrows_ports(farmhand_call):
    """The ports-only axis: 'just the inlets' was not expressible before."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid, NODE_KEY)
        result = _inspect(farmhand_call, bid, node_id, ["ports"], by_dir=["inlet"])
        assert set(result["ports"]) == {"inlets"}
        assert result["ports"]["inlets"]
        assert "unmatched" not in result
    finally:
        _close(farmhand_call, bid)


def test_inspect_by_dir_with_bag_reports_the_miss(farmhand_call):
    """Ports carry no bag, so by_bag excludes them — and by_dir says so.

    This is the one place a sibling-axis exclusion IS surfaced: mixing a
    settings axis with a ports axis is caller confusion, not narrowing.
    """
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _inspect(farmhand_call, bid, node_id, ["ports"], by_dir=["inlet"], by_bag=["example"])
        assert result["ports"] == {}
        assert result["unmatched"]["by_dir"] == ["inlet"]
    finally:
        _close(farmhand_call, bid)


def test_inspect_by_dir_rejects_an_unknown_direction(farmhand_call):
    """A closed enum is validated at the protocol boundary."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid, NODE_KEY)
        raw = _call(
            farmhand_call,
            "haybale-graph-editor_inspect_node",
            {"binding_id": bid, "node_id": node_id, "get": ["ports"], "by_dir": ["inlets"]},
        )
        assert raw.isError
    finally:
        _close(farmhand_call, bid)


def test_inspect_reports_validator_presence_at_all_depth(farmhand_call):
    """The validator is the only constraint that rejects a write — surface it.

    min/max come back too but are UI-only hints; without this signal the agent
    sees the decorative constraint and not the enforcing one.
    """
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        rows = _settings_by_name(
            _inspect(
                farmhand_call,
                bid,
                node_id,
                ["settings"],
                data="all",
                by_bag=["example"],
                by_category=["validator"],
            )
        )
        assert rows["even_int"]["validator"]["name"]
        # An unvalidated field carries no key at all — absence is the common case.
        plain = _settings_by_name(
            _inspect(farmhand_call, bid, node_id, ["settings"], data="all", by_name=["example_int"])
        )
        assert "validator" not in plain["example_int"]
    finally:
        _close(farmhand_call, bid)


def test_summary_reports_per_bag_counts(farmhand_call):
    """setting_counts turns the survey call into an informed fetch decision."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _inspect(farmhand_call, bid, node_id, ["summary"])
        assert result["setting_counts"]["example"] > 0
        assert "props" not in result["setting_counts"]  # framework bag excluded
        assert "example:" in result["summary"]
    finally:
        _close(farmhand_call, bid)


def test_inspect_state_reports_stage_booleans(farmhand_call):
    """`state` carries per-stage lifecycle flags — the post-hot-reload diagnostic."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        state = _inspect(farmhand_call, bid, node_id, ["state"])["state"]
        for key in (
            "is_valid",
            "is_registered",
            "is_imported",
            "is_instantiated",
            "is_initialized",
            "is_structural",
            "has_test_passed",
        ):
            assert isinstance(state[key], bool), key
        assert state["errors"] == []
        assert isinstance(state["warnings"], list)
        assert state["is_stand_in"] is False
    finally:
        _close(farmhand_call, bid)


def test_inspect_names_a_stand_in_by_its_own_key(farmhand_call):
    """An agent must see that edits to a stand-in other than its props are not saved."""
    unknown = "haybale-testing:node:NoSuchNode"
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid, key=unknown)
        result = _inspect(farmhand_call, bid, node_id, ["state"])

        assert result["state"]["is_stand_in"] is True
        assert f"({unknown})" in result["summary"]
    finally:
        _close(farmhand_call, bid)


def test_inspect_round_trips_into_set_property(farmhand_call):
    """The contract that motivates the tool: a row's 'name' is what set_property takes."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        # The realistic drill-down: info to find the name, then value on just it.
        info = _settings_by_name(_inspect(farmhand_call, bid, node_id, ["settings"]))
        assert "example_int" in info
        before = _settings_by_name(
            _inspect(farmhand_call, bid, node_id, ["settings"], data="value", by_name=["example_int"])
        )
        assert before["example_int"]["value"] == 3

        _call(
            farmhand_call,
            "haybale-graph-editor_set_property",
            {"binding_id": bid, "node_id": node_id, "name": "example_int", "value": 42},
        )
        after = _settings_by_name(
            _inspect(farmhand_call, bid, node_id, ["settings"], data="value", by_name=["example_int"])
        )
        assert after["example_int"]["value"] == 42
        assert after["example_int"]["is_set"] is True  # now overridden
        assert after["example_int"]["default"] == 3  # what a reset would restore
    finally:
        _close(farmhand_call, bid)


def test_set_property_reports_silent_validator_rejection(farmhand_call):
    """even_int's validator drops odd writes silently; the tool must not report success."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = _call(
            farmhand_call,
            "haybale-graph-editor_set_property",
            {"binding_id": bid, "node_id": node_id, "name": "even_int", "value": 7},
        )
        assert result.isError is True
        assert "[set_rejected]" in result.content[0].text
        # And the value really is unchanged.
        rows = _settings_by_name(
            _inspect(farmhand_call, bid, node_id, ["settings"], data="value", by_name=["even_int"])
        )
        assert rows["even_int"]["value"] == 4
    finally:
        _close(farmhand_call, bid)


def test_set_property_accepts_valid_value(farmhand_call):
    """The verification must not flag a legitimate write."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        result = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_set_property",
                {"binding_id": bid, "node_id": node_id, "name": "even_int", "value": 8},
            )
        )
        assert "8" in result["summary"]
    finally:
        _close(farmhand_call, bid)


def test_inspect_rejects_empty_and_unknown_sections(farmhand_call):
    """get= is forced at two layers: the schema rejects [], the tool rejects bad names.

    minItems/enum in input_schema_override are enforced by the MCP host BEFORE
    run() executes, so an empty or misspelled section never reaches the tool
    body — the in-body guards remain as defence for non-MCP callers.
    """
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid)
        empty = _call(
            farmhand_call,
            "haybale-graph-editor_inspect_node",
            {"binding_id": bid, "node_id": node_id, "get": []},
        )
        assert empty.isError is True
        assert "non-empty" in empty.content[0].text

        bad = _call(
            farmhand_call,
            "haybale-graph-editor_inspect_node",
            {"binding_id": bid, "node_id": node_id, "get": ["bogus"]},
        )
        assert bad.isError is True
        # Either layer may catch it; both name the offending value.
        assert "bogus" in bad.content[0].text
    finally:
        _close(farmhand_call, bid)


def test_inspect_unknown_node_is_stable_error(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        result = _call(
            farmhand_call,
            "haybale-graph-editor_inspect_node",
            {"binding_id": bid, "node_id": "ghost", "get": ["summary"]},
        )
        assert result.isError is True
        assert "[node_not_found]" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


# ---------------------------------------------------------------------------
# set_metadata / query_graph metadata
# ---------------------------------------------------------------------------


def test_query_graph_reports_metadata(farmhand_call):
    """Metadata rides along on the orientation call — no extra tool slot."""
    bid = _new_graph(farmhand_call)
    try:
        query = call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))
        meta = query["metadata"]
        assert meta["label"] == ""
        assert meta["version"] == "1.0.0"
        # Read-only stamps ride along too.
        assert meta["created_at"]
        assert "filestem" in meta
    finally:
        _close(farmhand_call, bid)


def test_set_metadata_writes_several_fields(farmhand_call):
    """Metadata fields are naturally set together, so one call takes many."""
    bid = _new_graph(farmhand_call)
    try:
        result = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_set_metadata",
                {"binding_id": bid, "label": "Face Tracker", "description": "Tracks faces"},
            )
        )
        assert result["metadata"]["label"] == "Face Tracker"
        assert result["metadata"]["description"] == "Tracks faces"

        query = call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))
        assert query["metadata"]["label"] == "Face Tracker"
    finally:
        _close(farmhand_call, bid)


def test_set_metadata_leaves_omitted_fields_alone(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        _call(
            farmhand_call,
            "haybale-graph-editor_set_metadata",
            {"binding_id": bid, "author": "ann"},
        )
        result = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_set_metadata",
                {"binding_id": bid, "label": "L"},
            )
        )
        assert result["metadata"]["author"] == "ann"
        assert result["metadata"]["label"] == "L"
    finally:
        _close(farmhand_call, bid)


def test_set_metadata_with_no_fields_is_a_stable_error(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        result = _call(farmhand_call, "haybale-graph-editor_set_metadata", {"binding_id": bid})
        assert result.isError is True
        assert "[no_fields_given]" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


def test_set_metadata_unknown_graph_is_a_stable_error(farmhand_call):
    result = _call(
        farmhand_call,
        "haybale-graph-editor_set_metadata",
        {"binding_id": "no-such-graph", "label": "L"},
    )
    assert result.isError is True
    assert "[graph_not_found]" in result.content[0].text


def test_set_property_on_a_pooled_inlet_raises_no_own_value(farmhand_call):
    """A pooled inlet's value comes only from its edges: the tool names that, not 'unknown property'."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid, CALLBACK_NODE_KEY)
        result = _call(
            farmhand_call,
            "haybale-graph-editor_set_property",
            {"binding_id": bid, "node_id": node_id, "name": "pooled_float_inlet", "value": 3.0},
        )
        assert result.isError is True
        assert "[no_own_value]" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


def test_set_property_on_a_linked_inlet_writes_and_reports_the_own_value(farmhand_call):
    """An edge's value stands in front of the own value; the write targets and reports the own one."""
    bid = _new_graph(farmhand_call)
    try:
        src = _add(farmhand_call, bid, NODE_KEY)
        sink = _add(farmhand_call, bid, NODE_KEY)
        connect = _call(
            farmhand_call,
            "haybale-graph-editor_connect",
            {
                "binding_id": bid,
                "source_node_id": src,
                "outlet": "result",
                "sink_node_id": sink,
                "inlet": "value_a",
            },
        )
        assert connect.isError is not True
        result = _call(
            farmhand_call,
            "haybale-graph-editor_set_property",
            {"binding_id": bid, "node_id": sink, "name": "value_a", "value": 42.0},
        )
        assert result.isError is not True, result.content[0].text
        assert "42.0" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


def _swinglet_node(farmhand_call, bid, probe: str) -> str:
    from haybale_testing.nodes.testbed import swinglet_probe

    return _add(farmhand_call, bid, getattr(swinglet_probe, probe).class_identity.registry_key)


def test_inspect_files_a_swinglet_under_its_own_group(farmhand_call):
    """A swinglet is neither inlet nor outlet in Farmhand's report; by_dir names it."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _swinglet_node(farmhand_call, bid, "SwingletPassProbeNode")
        ports = _inspect(farmhand_call, bid, node_id, ["ports"])["ports"]
        assert set(ports) == {"swinglets"}
        assert [row["name"] if "name" in row else row["id"] for row in ports["swinglets"]] == ["s"]

        kept = _inspect(farmhand_call, bid, node_id, ["ports"], by_dir=["swinglet"])
        assert set(kept["ports"]) == {"swinglets"}

        dropped = _inspect(farmhand_call, bid, node_id, ["ports"], by_dir=["inlet"])
        assert not dropped.get("ports")
    finally:
        _close(farmhand_call, bid)


def test_query_detail_reports_a_swinglets_outgoing_ceiling(farmhand_call):
    """Only a swinglet's row carries outgoing_takes_many; an inlet's does not."""
    bid = _new_graph(farmhand_call)
    try:
        control_id = _swinglet_node(farmhand_call, bid, "SwingletControlProbeNode")
        pass_id = _swinglet_node(farmhand_call, bid, "SwingletPassProbeNode")
        math_id = _add(farmhand_call, bid, NODE_KEY)
        detailed = call_tool_json(
            _call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid, "detail": True})
        )
        rows = {n["node_id"]: {p["id"]: p for p in n["ports"]} for n in detailed["nodes"]}

        flow = rows[control_id]["flow"]
        assert flow["direction"] == "swinglet"
        assert flow["takes_many_links"] is True
        assert flow["outgoing_takes_many"] is False
        assert "outgoing_takes_many" in rows[pass_id]["s"]
        inlet = next(p for p in rows[math_id].values() if p["direction"] == "inlet")
        assert "outgoing_takes_many" not in inlet
    finally:
        _close(farmhand_call, bid)


def test_connect_the_reverse_of_an_existing_edge_is_connect_failed(farmhand_call):
    """The graph refuses a second edge between the same two pins, in either direction."""
    bid = _new_graph(farmhand_call)
    try:
        v1 = _swinglet_node(farmhand_call, bid, "SwingletVisualProbeNode")
        v2 = _swinglet_node(farmhand_call, bid, "SwingletVisualProbeNode")
        link = {"binding_id": bid, "outlet": "note", "inlet": "note"}
        first = _call(
            farmhand_call, "haybale-graph-editor_connect", {**link, "source_node_id": v1, "sink_node_id": v2}
        )
        assert first.isError is False

        reverse = _call(
            farmhand_call, "haybale-graph-editor_connect", {**link, "source_node_id": v2, "sink_node_id": v1}
        )
        assert reverse.isError is True
        assert "[connect_failed]" in reverse.content[0].text
    finally:
        _close(farmhand_call, bid)


def _operate(farmhand_call, bid, node_id, port_id, value=None):
    return _call(
        farmhand_call,
        "haybale-graph-editor_operate",
        {"binding_id": bid, "node_id": node_id, "port_id": port_id, "value": value},
    )


def _add_math(farmhand_call, bid) -> str:
    return call_tool_json(
        _call(farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY})
    )["node_id"]


def _entry_unsaved(farmhand_call, bid) -> bool:
    listing = call_tool_json(_call(farmhand_call, "haybale-haystack_list_graphs", {}))
    return next(row for row in listing["open"] if row["binding_id"] == bid)["unsaved"]


def test_operate_writes_a_shown_widget(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add_math(farmhand_call, bid)
        saved = call_tool_json(
            _call(
                farmhand_call,
                "haybale-haystack_save_graph",
                {"binding_id": bid, "save_as": "graphs/farmhand_operate.haywire"},
            )
        )
        bid = saved["binding_id"]
        assert _entry_unsaved(farmhand_call, bid) is False

        result = _operate(farmhand_call, bid, node_id, "value_a", 3.5)
        assert result.isError is not True
        assert "3.5" in call_tool_json(result)["summary"]
        assert _entry_unsaved(farmhand_call, bid) is True
    finally:
        listing = call_tool_json(_call(farmhand_call, "haybale-haystack_list_graphs", {}))
        for row in listing["open"]:
            _close(farmhand_call, row["binding_id"])


def test_operate_same_value_does_not_mark_unsaved(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add_math(farmhand_call, bid)
        bid = call_tool_json(
            _call(
                farmhand_call,
                "haybale-haystack_save_graph",
                {"binding_id": bid, "save_as": "graphs/farmhand_operate_same.haywire"},
            )
        )["binding_id"]
        same = _operate(farmhand_call, bid, node_id, "value_a", 0.0)  # the default
        assert same.isError is not True
        assert _entry_unsaved(farmhand_call, bid) is False
    finally:
        listing = call_tool_json(_call(farmhand_call, "haybale-haystack_list_graphs", {}))
        for row in listing["open"]:
            _close(farmhand_call, row["binding_id"])


def test_operate_refuses_a_hidden_widget(farmhand_call):
    """An outlet shows no widget under the default strategy."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add_math(farmhand_call, bid)
        result = _operate(farmhand_call, bid, node_id, "result", 1.0)
        assert result.isError is True
        assert "[not_operable]" in result.content[0].text
        missing = _operate(farmhand_call, bid, node_id, "no_such_port", 1.0)
        assert "[not_operable]" in missing.content[0].text
    finally:
        _close(farmhand_call, bid)


def test_operate_refuses_when_only_the_show_widget_strategy_hides_it(farmhand_call):
    """value_a has a widget, accepts its own value and is unlinked: only
    ``should_show_widget()`` (strategy NEVER) can refuse it.
    """
    from unittest.mock import patch

    from haywire.core.types.port import DataPort

    bid = _new_graph(farmhand_call)
    try:
        node_id = _add_math(farmhand_call, bid)
        assert _operate(farmhand_call, bid, node_id, "value_a", 1.0).isError is not True  # control
        with patch.object(DataPort, "should_show_widget", return_value=False):
            result = _operate(farmhand_call, bid, node_id, "value_a", 2.0)
        assert result.isError is True
        assert "[not_operable]" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


def test_operate_refuses_a_linked_inlet(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        src = _add_math(farmhand_call, bid)
        sink = _add_math(farmhand_call, bid)
        connected = _call(
            farmhand_call,
            "haybale-graph-editor_connect",
            {
                "binding_id": bid,
                "source_node_id": src,
                "outlet": "result",
                "sink_node_id": sink,
                "inlet": "value_a",
            },
        )
        assert connected.isError is not True
        result = _operate(farmhand_call, bid, sink, "value_a", 2.0)
        assert result.isError is True
        assert "[not_operable]" in result.content[0].text
        # the unlinked sibling is still operable
        assert _operate(farmhand_call, bid, sink, "value_b", 2.0).isError is not True
    finally:
        _close(farmhand_call, bid)


def test_operate_reports_a_write_the_route_refused(farmhand_call):
    from unittest.mock import patch

    from haywire.core.graph.edit_route import EditRoute

    bid = _new_graph(farmhand_call)
    try:
        node_id = _add_math(farmhand_call, bid)
        with patch.object(EditRoute, "set_port", return_value=False):
            result = _operate(farmhand_call, bid, node_id, "value_a", 2.0)
        assert result.isError is True
        assert "[operate_refused]" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


# ---------------------------------------------------------------------------
# writes through the edit route / Editor verbs: undo and unsaved behaviour
# ---------------------------------------------------------------------------


def _live_editor(bid):
    """The studio-side Editor for an open graph (the server runs in this process)."""
    from haybale_graph_editor.states.graph_app_state import GraphAppState
    from haywire.core.di.context import get_library_state_container

    state = get_library_state_container().get(GraphAppState)
    assert state is not None
    container = state.get(bid)
    assert container is not None
    return container.editor


def _save_as(farmhand_call, bid, name):
    return call_tool_json(
        _call(farmhand_call, "haybale-haystack_save_graph", {"binding_id": bid, "save_as": name})
    )["binding_id"]


def _close_all(farmhand_call):
    listing = call_tool_json(_call(farmhand_call, "haybale-haystack_list_graphs", {}))
    for row in listing["open"]:
        _close(farmhand_call, row["binding_id"])


def test_operate_marks_unsaved_and_records_nothing(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add_math(farmhand_call, bid)
        bid = _save_as(farmhand_call, bid, "graphs/farmhand_operate_norecord.haywire")
        editor = _live_editor(bid)
        editor.history_manager.clear()  # drop the recorded add_node so only the operate write is in question
        assert editor.can_undo() is False
        assert _operate(farmhand_call, bid, node_id, "value_a", 3.5).isError is not True
        assert _entry_unsaved(farmhand_call, bid) is True
        assert editor.can_undo() is False
        assert editor.get_node_wrapper(node_id).node.ports["value_a"].data.get_own_value() == 3.5
    finally:
        _close_all(farmhand_call)


def _promote(farmhand_call, bid, node_id):
    return _call(
        farmhand_call,
        "haybale-graph-editor_promote_setting",
        {"binding_id": bid, "node_id": node_id, "accessor": "example", "field": "example_int"},
    )


def test_promote_is_one_undo_step(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        node_id = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_add_node",
                {"binding_id": bid, "registry_key": "haybale-testing:node:SettingsProbeNode"},
            )
        )["node_id"]
        editor = _live_editor(bid)
        node = editor.get_node_wrapper(node_id).node
        before = set(node.ports.keys())
        assert _promote(farmhand_call, bid, node_id).isError is not True
        added = set(node.ports.keys()) - before
        assert len(added) == 1
        assert editor.undo() is True
        assert set(node.ports.keys()) == before
        assert _promote(farmhand_call, bid, node_id).isError is not True
        unknown = _call(
            farmhand_call,
            "haybale-graph-editor_promote_setting",
            {"binding_id": bid, "node_id": node_id, "accessor": "example", "field": "no_such_field"},
        )
        assert unknown.isError is True
        assert "[not_promotable]" in unknown.content[0].text
    finally:
        _close_all(farmhand_call)


def test_demote_is_one_undo_step(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        node_id = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_add_node",
                {"binding_id": bid, "registry_key": "haybale-testing:node:SettingsProbeNode"},
            )
        )["node_id"]
        editor = _live_editor(bid)
        node = editor.get_node_wrapper(node_id).node
        before = set(node.ports.keys())
        assert _promote(farmhand_call, bid, node_id).isError is not True
        port_id = next(iter(set(node.ports.keys()) - before))
        demoted = _call(
            farmhand_call,
            "haybale-graph-editor_demote_setting",
            {"binding_id": bid, "node_id": node_id, "port_id": port_id},
        )
        assert demoted.isError is not True
        assert port_id not in node.ports
        assert editor.undo() is True
        assert port_id in node.ports
        missing = _call(
            farmhand_call,
            "haybale-graph-editor_demote_setting",
            {"binding_id": bid, "node_id": node_id, "port_id": "no_such_port"},
        )
        assert missing.isError is True
        assert "[demote_failed]" in missing.content[0].text
    finally:
        _close_all(farmhand_call)


def test_set_metadata_marks_unsaved_and_undoes(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        bid = _save_as(farmhand_call, bid, "graphs/farmhand_meta_undo.haywire")
        assert _entry_unsaved(farmhand_call, bid) is False
        editor = _live_editor(bid)
        before = (editor.graph.meta.label, editor.graph.meta.description)
        result = _call(
            farmhand_call,
            "haybale-graph-editor_set_metadata",
            {"binding_id": bid, "label": "Face Tracker", "description": "Tracks faces"},
        )
        assert result.isError is not True
        assert _entry_unsaved(farmhand_call, bid) is True
        assert editor.undo() is True
        assert (editor.graph.meta.label, editor.graph.meta.description) == before
    finally:
        _close_all(farmhand_call)


def test_a_farmhand_call_ends_before_the_users_next_edit(farmhand_call):
    """A Farmhand value write is its own step even when the user writes right after it."""
    from haywire.core.graph.setting_owner import setting_owner

    bid = _new_graph(farmhand_call)
    try:
        agent_node, user_node = (
            call_tool_json(
                _call(
                    farmhand_call,
                    "haybale-graph-editor_add_node",
                    {"binding_id": bid, "registry_key": SETTINGS_NODE_KEY},
                )
            )["node_id"]
            for _ in range(2)
        )
        editor = _live_editor(bid)
        editor.history_manager.clear()
        agent_bag = editor.get_node_wrapper(agent_node).node.example
        user_bag = editor.get_node_wrapper(user_node).node.example
        agent_before, user_before = agent_bag.example_int, user_bag.example_float

        result = _call(
            farmhand_call,
            "haybale-graph-editor_set_property",
            {"binding_id": bid, "node_id": agent_node, "name": "example_int", "value": agent_before + 7},
        )
        assert result.isError is not True
        owner = setting_owner(editor.graph, user_bag)
        assert owner is not None
        assert editor.set_setting(owner, "example_float", 0.25, merge_owner=object()) is True

        assert editor.undo() is True
        assert user_bag.example_float == user_before
        assert agent_bag.example_int == agent_before + 7
        assert editor.undo() is True
        assert agent_bag.example_int == agent_before
    finally:
        _close_all(farmhand_call)


def test_operate_refuses_a_non_operable_port(farmhand_call):
    """value_a is shown, unlinked and accepts its own value: only ``operable=False`` refuses it."""
    from unittest.mock import PropertyMock, patch

    from haywire.core.types.port import DataPort

    bid = _new_graph(farmhand_call)
    try:
        node_id = _add_math(farmhand_call, bid)
        with patch.object(DataPort, "operable", new_callable=PropertyMock, return_value=False):
            result = _operate(farmhand_call, bid, node_id, "value_a", 2.0)
        assert result.isError is True
        assert "[not_operable]" in result.content[0].text
        assert "haybale-graph-editor_set_property" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


def test_previous_setup_tool_applies_and_refuses_bad_input(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        held_id = _add_math(farmhand_call, bid)
        plain_id = _add_math(farmhand_call, bid)
        editor = _live_editor(bid)
        held = editor.get_node_wrapper(held_id)
        held.set_previous_setup(held.serialize()["node_data"])
        editor.history_manager.clear()

        bogus = _call(
            farmhand_call,
            "haybale-graph-editor_previous_setup",
            {"binding_id": bid, "node_ids": [held_id], "action": "bogus"},
        )
        assert bogus.isError is True
        assert "[bad_action]" in bogus.content[0].text

        none_held = _call(
            farmhand_call,
            "haybale-graph-editor_previous_setup",
            {"binding_id": bid, "node_ids": [plain_id], "action": "apply"},
        )
        assert none_held.isError is True
        assert "[no_previous_setup]" in none_held.content[0].text
        assert editor.can_undo() is False

        applied = _call(
            farmhand_call,
            "haybale-graph-editor_previous_setup",
            {"binding_id": bid, "node_ids": [held_id], "action": "apply"},
        )
        assert applied.isError is not True
        assert editor.get_node_wrapper(held_id).previous_setup is None
        assert editor.can_undo() is True
    finally:
        _close_all(farmhand_call)


def test_arrange_all_moves_the_nodes_and_undoes_in_one_step(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        for _ in range(3):
            _call(
                farmhand_call, "haybale-graph-editor_add_node", {"binding_id": bid, "registry_key": NODE_KEY}
            )
        result = call_tool_json(
            _call(farmhand_call, "haybale-graph-editor_arrange", {"binding_id": bid, "scope": "all"})
        )
        assert result["moved"] == 3
        undo = call_tool_json(_call(farmhand_call, "haybale-graph-editor_undo", {"binding_id": bid}))
        assert undo["performed"] is True
        # the arrange was one step: the three nodes are still there
        query = call_tool_json(_call(farmhand_call, "haybale-graph-editor_query_graph", {"binding_id": bid}))
        assert query["total"] == 3
    finally:
        _close(farmhand_call, bid)


def test_arrange_from_a_node_needs_a_known_node(farmhand_call):
    bid = _new_graph(farmhand_call)
    try:
        missing = _call(farmhand_call, "haybale-graph-editor_arrange", {"binding_id": bid, "scope": "flow"})
        assert missing.isError is True
        assert "[node_required]" in missing.content[0].text
        ghost = _call(
            farmhand_call,
            "haybale-graph-editor_arrange",
            {"binding_id": bid, "scope": "downstream", "node_id": "ghost"},
        )
        assert "[node_not_found]" in ghost.content[0].text
        node_ids = [
            call_tool_json(
                _call(
                    farmhand_call,
                    "haybale-graph-editor_add_node",
                    {"binding_id": bid, "registry_key": NODE_KEY},
                )
            )["node_id"]
            for _ in range(2)
        ]
        two = _call(
            farmhand_call,
            "haybale-graph-editor_arrange",
            {"binding_id": bid, "scope": "upstream", "node_ids": node_ids},
        )
        assert "[one_start_node]" in two.content[0].text
        flow = call_tool_json(
            _call(
                farmhand_call,
                "haybale-graph-editor_arrange",
                {"binding_id": bid, "scope": "flow", "node_ids": node_ids},
            )
        )
        assert flow["moved"] == 2
        bad = _call(farmhand_call, "haybale-graph-editor_arrange", {"binding_id": bid, "scope": "sideways"})
        assert "[bad_scope]" in bad.content[0].text
    finally:
        _close(farmhand_call, bid)


MODEL_NODE_KEY = "haybale-models:node:ResolveModelNode"
MODEL_VALUE = {"catalog": "haybale-x:catalog:Whisper"}


@pytest.mark.parametrize("tool", ["set_property", "operate"])
def test_a_value_the_port_converts_is_no_rejection(farmhand_call, tool):
    """A MODEL_REF port stores a dict as a ModelRef; the tool compares the converted request (#244)."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid, MODEL_NODE_KEY)
        if tool == "set_property":
            args = {"binding_id": bid, "node_id": node_id, "name": "model", "value": MODEL_VALUE}
        else:
            args = {"binding_id": bid, "node_id": node_id, "port_id": "model", "value": MODEL_VALUE}
        result = _call(farmhand_call, f"haybale-graph-editor_{tool}", args)
        assert result.isError is not True, result.content[0].text
        assert "Whisper" in result.content[0].text
    finally:
        _close(farmhand_call, bid)


SAVE_IMAGE_KEY = "haybale-image:node:SaveImageNode"


def _bag_rows(result, bag: str) -> list[dict]:
    """The rows of settings bag ``bag``, at any data depth."""
    per_bag = result["settings"][bag]
    if isinstance(per_bag, dict):  # info depth: category -> rows
        return [row for group in per_bag.values() for row in group]
    return per_bag


def test_set_property_of_a_save_image_path_shows_its_formats_settings(farmhand_call):
    """A path in its dict form reaches Save Image's handler as a path: only JPEG settings show (#654)."""
    bid = _new_graph(farmhand_call)
    try:
        node_id = _add(farmhand_call, bid, SAVE_IMAGE_KEY)
        path = {"volume": "haywire-core:volume:project", "relative": "out.jpg"}
        result = _call(
            farmhand_call,
            "haybale-graph-editor_set_property",
            {"binding_id": bid, "node_id": node_id, "name": "path", "value": path},
        )
        assert result.isError is not True, result.content[0].text

        shown = _inspect(farmhand_call, bid, node_id, ["settings"], by_bag=["png", "jpeg"])
        png, jpeg = _bag_rows(shown, "png"), _bag_rows(shown, "jpeg")
        assert png
        assert jpeg
        assert all(row.get("ui_state") == "hidden" for row in png)
        assert not any("ui_state" in row for row in jpeg)
    finally:
        _close(farmhand_call, bid)
