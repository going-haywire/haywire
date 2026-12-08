from __future__ import annotations

from haywire.core.node.inspector import PortInfo, SettingInfo
from haywire_studio.packaging.docs.model import ComponentRecord, LibraryDoc
from haywire_studio.packaging.docs.render import (
    naming_report,
    render_component,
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


def test_naming_skips_a_node_template():
    assert _naming(_named("node", "DataNodeTemplate", "Data Node", template=True)) == []


def test_naming_skips_a_record_without_class_name():
    assert _naming(_named("node", "", "anything")) == []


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


def test_readme_inserts_placeholder_marker_when_existing_readme_lacks_it():
    doc = LibraryDoc("lib", "Lib", "1.0.0", "A lib", [])
    existing = "# Some README\n\nno marker here"
    out = render_readme(doc, notes="", existing_readme=existing)
    assert "marketstall:share-url:start" in out
