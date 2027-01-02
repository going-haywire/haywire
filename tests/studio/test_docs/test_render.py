from __future__ import annotations

import pytest

from haywire.core.library.kinds import kind_registry_map
from haywire.core.node.inspector import PortInfo, SettingInfo
from haywire_studio.packaging.docs.model import ComponentRecord, LibraryDoc
from haywire_studio.packaging.docs.render import (
    _KIND_ORDER,
    coverage_report,
    doc_filename,
    naming_report,
    render_component,
    render_overview,
    render_quickref,
    render_readme,
)


def _doc():
    visible = ComponentRecord(
        registry_key="lib:node:resize",
        kind="node",
        library_id="lib",
        label="Resize",
        description="Resize an image",
        deprecation="",
        hidden=False,
        search_tags=["image"],
        menu="image/ops",
        docstring="",
        ports=[],
        settings=[],
        extra={},
    )
    hidden = ComponentRecord(
        registry_key="lib:node:reroute",
        kind="node",
        library_id="lib",
        label="Reroute",
        description="internal",
        deprecation="",
        hidden=True,
        search_tags=[],
        menu="",
        docstring="",
        ports=[],
        settings=[],
        extra={},
    )
    return LibraryDoc("lib", "Lib", "1.0.0", "A lib", [visible, hidden])


def test_doc_filename_replaces_colons():
    assert doc_filename("lib:node:resize") == "lib.node.resize.md"


def test_quickref_lists_registry_keys_and_excludes_hidden():
    out = render_quickref(_doc())
    assert "lib:node:resize" in out  # agents key on registry_key
    assert "lib:node:reroute" not in out  # hidden excluded


def test_overview_uses_labels_not_keys_and_excludes_hidden():
    out = render_overview(_doc())
    assert "Resize" in out  # humans see labels
    assert "lib:node:resize" not in out  # keys are agent-only
    assert "Reroute" not in out  # hidden excluded


def test_a_notes_page_comes_between_the_description_and_the_catalog():
    """The notes page reads as the library's introduction in the Overview tab (#331)."""
    out = render_overview(_doc(), notes="## Getting started\nWire a Resize after a Load.")
    order = ["# Lib", "A lib", "## Getting started", "Wire a Resize after a Load.", "**Resize**"]
    assert [out.index(part) for part in order] == sorted(out.index(part) for part in order)


@pytest.mark.parametrize("notes", ["", " \n\n"])
def test_an_overview_without_a_notes_page_is_unchanged(notes):
    """A library with no notes page, or a blank one, gets the overview it got before #331.

    A characterization test: the expected page is the output of ``render_overview`` before #331.
    """
    assert (
        render_overview(_doc(), notes=notes)
        == "# Lib\n\nA lib\n\n## Nodes\n### Image\n- **Resize** — Resize an image\n"
    )


def test_render_component_node_lists_ports():
    rec = ComponentRecord(
        registry_key="lib:node:resize",
        kind="node",
        library_id="lib",
        label="Resize",
        description="Resize an image",
        deprecation="",
        hidden=False,
        search_tags=[],
        menu="",
        docstring="Does the resize.",
        ports=[
            PortInfo(
                "img",
                "inlet",
                "Image",
                "the image",
                "haywire-core:wire:DataWire",
                "dependent",
                "lib:type:image",
                False,
                "",
            )
        ],
        settings=[],
        extra={},
    )
    out = render_component(rec)
    assert "## Inlets\n\n- **Image** · `image` — the image" in out  # label and short type in the body
    assert "`img` (`lib:type:image`)" in out  # id and full type key under Reference
    assert "lib:node:resize" not in out  # the editor's Identifiers panel shows the key
    assert "Does the resize." in out  # verbatim docstring


def test_render_component_puts_prose_first_and_reference_last():
    rec = ComponentRecord(
        registry_key="lib:node:resize",
        kind="node",
        library_id="lib",
        label="Resize",
        description="Resize an image",
        deprecation="",
        hidden=False,
        docstring="Does the resize.",
        instructions="Wire an image in.",
        ports=[PortInfo("img", "inlet", "Image", "", None, None, "lib:type:image", False, "")],
        class_name="ResizeNode",
    )
    out = render_component(rec)
    order = [
        "# Resize",
        "Resize an image",
        "Does the resize.",
        "## Inlets",
        "## Agent Instructions",
        "## Reference",
        "`img` (`lib:type:image`)",
    ]
    assert [out.index(part) for part in order] == sorted(out.index(part) for part in order)
    assert "ResizeNode" not in out


def test_render_component_leaves_out_hidden_ports():
    rec = ComponentRecord(
        registry_key="lib:node:n",
        kind="node",
        library_id="lib",
        label="N",
        description="",
        deprecation="",
        hidden=False,
        ports=[
            PortInfo("shown", "inlet", "", "", None, None, None, False, ""),
            PortInfo("progress.main", "config", "", "", None, None, None, True, ""),
        ],
    )
    out = render_component(rec)
    assert "shown" in out
    assert "progress.main" not in out
    assert "## Config" not in out


def test_a_multi_line_port_description_stays_in_its_bullet():
    rec = ComponentRecord(
        registry_key="lib:node:list",
        kind="node",
        library_id="lib",
        label="List",
        description="Lists",
        deprecation="",
        hidden=False,
        search_tags=[],
        menu="",
        docstring="",
        ports=[
            PortInfo(
                "pattern",
                "inlet",
                "Pattern",
                "Such as *.png\nseparate with ; or |",
                "haywire-core:wire:DataWire",
                "dependent",
                "haywire-core:type:STRING",
                False,
                "",
            )
        ],
        settings=[],
        extra={},
    )
    out = render_component(rec)
    assert "- **Pattern** · `STRING` — Such as *.png  \n  separate with ; or |\n" in out


def test_render_component_orders_ports_inlet_config_outlet():
    """Ports render grouped by direction: inlets, then configs, then outlets."""
    rec = ComponentRecord(
        registry_key="lib:node:n",
        kind="node",
        library_id="lib",
        label="N",
        description="",
        deprecation="",
        hidden=False,
        search_tags=[],
        menu="",
        docstring="",
        ports=[
            PortInfo("out1", "outlet", "", "", "haywire-core:wire:DataWire", "dependent", None, False, ""),
            PortInfo("cfg1", "config", "", "", "haywire-core:wire:DataWire", "dependent", None, False, ""),
            PortInfo("in1", "inlet", "", "", "haywire-core:wire:DataWire", "dependent", None, False, ""),
        ],
        settings=[],
        extra={},
    )
    out = render_component(rec)
    assert out.index("in1") < out.index("cfg1") < out.index("out1")


def test_render_component_excludes_props_bag_settings():
    """The framework's `props` bag (NodeProperties: posX, posY, width, ...)
    must never appear in a node's rendered Settings table — it's framework
    chrome, not something the node author wrote, and documenting it would
    drown out (and misrepresent as node-specific) the author's own settings.
    """
    rec = ComponentRecord(
        registry_key="lib:node:resize",
        kind="node",
        library_id="lib",
        label="Resize",
        description="Resize an image",
        deprecation="",
        hidden=False,
        search_tags=[],
        menu="",
        docstring="",
        ports=[],
        settings=[
            SettingInfo(
                name="posX",
                bag="props",
                label="Position X",
                description="framework position",
                category="",
                default=0,
                type_name="int",
                validator_name=None,
                validator_doc=None,
            ),
            SettingInfo(
                name="quality",
                bag="example",
                label="Quality",
                description="resize quality",
                category="",
                default="high",
                type_name="str",
                validator_name=None,
                validator_doc=None,
            ),
        ],
        extra={},
    )
    out = render_component(rec)
    assert "quality" in out  # author's own setting is documented
    assert "posX" not in out  # framework props bag is excluded entirely


def test_coverage_flags_missing_description():
    rec = ComponentRecord(
        registry_key="lib:type:x",
        kind="type",
        library_id="lib",
        label="X",
        description="",
        deprecation="",
        hidden=False,
        search_tags=[],
        menu="",
        docstring="",
        ports=[],
        settings=[],
        extra={},
    )
    doc = LibraryDoc("lib", "Lib", "1.0.0", "", [rec])
    report = coverage_report(doc)
    assert any("lib:type:x" in line for line in report)


def _named(kind, class_name, label="", node_bases=None, template=False):
    return ComponentRecord(
        registry_key=f"lib:{kind}:{class_name}",
        kind=kind,
        library_id="lib",
        label=label,
        description="d",
        deprecation="",
        hidden=False,
        template=template,
        class_name=class_name,
        node_bases=node_bases or [],
    )


def _naming(*records):
    return naming_report(LibraryDoc("lib", "Lib", "1.0.0", "", list(records)))


def test_naming_passes_conforming_components():
    assert (
        _naming(
            _named("node", "LoadImageNode", "Load Image"),
            _named("node", "MidiSendNode", "MIDI Send"),  # letters only: case and spaces don't count
            _named("node", "PoseEstimatorNode", "Pose Estimator", node_bases=["BaseEstimatorNode"]),
            _named("widget", "SliderWidget"),
            _named("type", "FILE_PATH"),
            _named("type", "VEC3F"),
            _named("adapter", "ImageToRgbAdapter"),  # other kinds are not checked
        )
        == []
    )


def test_naming_flags_node_without_node_suffix():
    assert _naming(_named("node", "ControlSwitch", "Control Switch")) == [
        "lib:node:ControlSwitch: naming: N1 class `ControlSwitch` does not end in `Node`"
    ]


def test_naming_flags_node_whose_label_differs():
    (line,) = _naming(_named("node", "BeginPlayNode", "Begin Player"))
    assert line.startswith("lib:node:BeginPlayNode: naming: N1")
    assert "'Begin Player'" in line


def test_naming_flags_test_prefix_beside_n1():
    (line,) = _naming(_named("node", "TestPrintNode", "Print"))
    assert "N1" in line
    assert "N9 class `TestPrintNode` starts with `Test`" in line


def test_naming_flags_widget_and_type():
    assert _naming(_named("widget", "SimpleLabel"), _named("type", "ArrayType")) == [
        "lib:widget:SimpleLabel: naming: W1 class `SimpleLabel` does not end in `Widget`",
        "lib:type:ArrayType: naming: T1 type `ArrayType` is not SCREAMING_SNAKE",
    ]


def test_naming_reports_a_misnamed_base_once_per_library():
    assert _naming(
        _named("node", "ToggleNode", "Toggle", node_bases=["WidgetNode"]),
        _named("node", "MenuNode", "Menu", node_bases=["WidgetNode"]),
    ) == ["lib: naming: N7 base class `WidgetNode` (of ToggleNode, MenuNode) is not `Base<X>Node`"]


def test_naming_skips_a_node_template():
    assert _naming(_named("node", "DataNodeTemplate", "Data Node", template=True)) == []


def test_naming_skips_a_record_without_class_name():
    assert _naming(_named("node", "", "anything")) == []


def test_coverage_report_holds_no_naming_lines():
    doc = LibraryDoc("lib", "Lib", "1.0.0", "", [_named("node", "ControlSwitch", "Control Switch")])
    assert coverage_report(doc) == ["lib:node:ControlSwitch: no docstring, no ports"]


def test_coverage_names_the_error_of_a_node_that_failed_to_build():
    rec = ComponentRecord(
        registry_key="lib:node:cam",
        kind="node",
        library_id="lib",
        label="Cam",
        description="d",
        deprecation="",
        hidden=False,
        docstring="doc",
        build_error="RuntimeError: no camera",
    )
    assert coverage_report(LibraryDoc("lib", "Lib", "1.0.0", "", [rec])) == [
        "lib:node:cam: no ports, building it failed: RuntimeError: no camera"
    ]


def _port(pid: str, direction: str = "inlet", described: bool = False, hidden: bool = False) -> PortInfo:
    return PortInfo(
        id=pid,
        direction=direction,
        label=pid.title(),
        description="",
        wire_type=None,
        role=None,
        data_type="lib:type:FLOAT",
        hidden=hidden,
        deprecation="",
        has_own_description=described,
    )


def _node_with(*ports: PortInfo, kind: str = "node", template: bool = False) -> ComponentRecord:
    """A node with nothing missing but what its ports lack."""
    return ComponentRecord(
        registry_key=f"lib:{kind}:probe",
        kind=kind,
        library_id="lib",
        label="Probe",
        description="d",
        deprecation="",
        hidden=False,
        docstring="doc",
        ports=list(ports),
        template=template,
    )


def _coverage(rec: ComponentRecord) -> list[str]:
    return coverage_report(LibraryDoc("lib", "Lib", "1.0.0", "", [rec]))


class TestPortsWithoutADescriptionOfTheirOwn:
    """Every port a node declares has a description of its own (issue #777); the report names the rest."""

    def test_one_line_names_every_such_port_of_a_node(self):
        (line,) = _coverage(
            _node_with(
                _port("exec"),
                _port("mode", "config"),
                _port("through", "swinglet"),
                _port("done", "outlet"),
            )
        )

        assert line.startswith("lib:node:probe:")
        for pid in ("exec", "mode", "through", "done"):
            assert f"`{pid}`" in line

    def test_a_described_port_is_not_named(self):
        (line,) = _coverage(_node_with(_port("exec"), _port("threshold", described=True)))

        assert "`exec`" in line
        assert "threshold" not in line

    def test_a_node_whose_ports_are_all_described_reports_nothing(self):
        assert (
            _coverage(_node_with(_port("exec", described=True), _port("done", "outlet", described=True)))
            == []
        )

    def test_a_hidden_port_is_named(self):
        """Hidden is where the card starts; the user can show the row, and then reads the description."""
        (line,) = _coverage(_node_with(_port("debug", hidden=True)))

        assert "`debug`" in line

    def test_a_macros_ports_are_checked(self):
        (line,) = _coverage(_node_with(_port("in_slot"), kind="macro"))

        assert "`in_slot`" in line

    def test_a_node_template_is_not_checked(self):
        """The wizard clones a template's ports: a description there would pass the check in every clone."""
        assert _coverage(_node_with(_port("x"), template=True)) == []

    def test_it_joins_the_nodes_other_gaps_on_its_one_line(self):
        rec = ComponentRecord(
            registry_key="lib:node:probe",
            kind="node",
            library_id="lib",
            label="Probe",
            description="",
            deprecation="",
            hidden=False,
            docstring="doc",
            ports=[_port("exec")],
        )

        (line,) = _coverage(rec)

        assert "no description" in line
        assert "`exec`" in line


def test_the_indexes_list_every_component_kind():
    assert set(_KIND_ORDER) == set(kind_registry_map())


MARKER = (
    "<!-- marketstall:share-url:start -->\n"
    "`https://example.com/subscribe`\n"
    "<!-- marketstall:share-url:end -->"
)


def test_readme_prepends_notes_and_preserves_marker_block():
    doc = LibraryDoc("lib", "Lib", "1.0.0", "A lib", [])
    existing = f"# old\n\n{MARKER}\n\nold catalog"
    out = render_readme(doc, notes="## Why this lib\nBecause.", existing_readme=existing)
    assert "## Why this lib" in out  # NOTES prepended
    assert "https://example.com/subscribe" in out  # marker content survived
    assert out.count("marketstall:share-url:start") == 1  # exactly one block


def test_readme_inserts_placeholder_marker_when_none_exists():
    doc = LibraryDoc("lib", "Lib", "1.0.0", "A lib", [])
    out = render_readme(doc, notes="", existing_readme=None)
    assert "marketstall:share-url:start" in out


def test_readme_inserts_placeholder_marker_when_existing_readme_lacks_it():
    doc = LibraryDoc("lib", "Lib", "1.0.0", "A lib", [])
    existing = "# Some README\n\nno marker here"
    out = render_readme(doc, notes="", existing_readme=existing)
    assert "marketstall:share-url:start" in out


def test_render_component_lists_a_swinglet_between_inlets_and_outlets():
    """A swinglet sorts after the inlets and before the outlets."""
    rec = ComponentRecord(
        registry_key="lib:node:n",
        kind="node",
        library_id="lib",
        label="N",
        description="",
        deprecation="",
        hidden=False,
        search_tags=[],
        menu="",
        docstring="",
        ports=[
            PortInfo("out1", "outlet", "", "", "haywire-core:wire:DataWire", "dependent", None, False, ""),
            PortInfo("sw1", "swinglet", "", "", "haywire-core:wire:DataWire", "dependent", None, False, ""),
            PortInfo("in1", "inlet", "", "", "haywire-core:wire:DataWire", "dependent", None, False, ""),
        ],
        settings=[],
        extra={},
    )
    out = render_component(rec)
    assert out.index("in1") < out.index("sw1") < out.index("out1")
