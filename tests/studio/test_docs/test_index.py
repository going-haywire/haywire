"""The library index: written by ``haywire docs``, read by the studio's ``LibraryIndex`` (#489)."""

from __future__ import annotations

from pathlib import Path

import pytest

from haywire.core.library.examples import ExampleFile, ExampleGraph
from haywire.core.library.index import INDEX_FILE, IndexSource, LibraryIndex
from haywire.core.node.inspector import PortInfo
from haywire_studio.packaging.docs.index import (
    LibraryExamples,
    build_index,
    index_source,
    render_index,
)
from haywire_studio.packaging.docs.model import ComponentRecord, LibraryDoc

pytestmark = pytest.mark.unit

_NO_EXAMPLES = LibraryExamples([], [], [])


def _node(key: str, ports: list[PortInfo], build_error: str = "") -> ComponentRecord:
    return ComponentRecord(
        registry_key=key,
        kind="node",
        library_id=key.split(":")[0],
        label=key.rsplit(":", 1)[-1],
        description="",
        deprecation="",
        hidden=False,
        ports=ports,
        build_error=build_error,
    )


def _port(port_id: str, direction: str, *chain: str, stored_from: int = 0) -> PortInfo:
    """A port of type *chain*, outermost first, whose values travel as ``chain[stored_from:]``."""
    return PortInfo(
        port_id,
        direction,
        "",
        "",
        "haywire-core:wire:DataWire",
        "dependent",
        chain[0],
        False,
        "",
        type_chain=chain,
        stored_chain=chain[stored_from:],
    )


def _write(tmp_path: Path, doc: LibraryDoc, examples: LibraryExamples = _NO_EXAMPLES) -> Path:
    """Write *doc*'s index into a module folder under *tmp_path* and return the folder."""
    module = tmp_path / "haybale_x"
    (module / "docs").mkdir(parents=True)
    (module / INDEX_FILE).write_text(render_index(build_index(doc, IndexSource(), examples)))
    return module


def test_the_index_records_a_port_type_and_the_type_its_values_travel_as(tmp_path):
    """Auto-wiring compares the second: a pooled ``ARRAY[INT]`` inlet takes an ``ARRAY[INT]`` wire."""
    pooled = _port("values", "inlet", "core:type:POOLED", "core:type:ARRAY", "core:type:INT", stored_from=1)
    doc = LibraryDoc("lib", "Lib", "1.0.0", "", [_node("lib:node:Sum", [pooled])])
    module = _write(tmp_path, doc)

    (port,) = LibraryIndex().ports("lib:node:Sum", module) or []

    assert port.type == ("core:type:POOLED", "core:type:ARRAY", "core:type:INT")
    assert port.data_type == ("core:type:ARRAY", "core:type:INT")


def test_a_node_that_could_not_be_built_has_unknown_ports_not_none(tmp_path):
    doc = LibraryDoc(
        "lib",
        "Lib",
        "1.0.0",
        "",
        [_node("lib:node:Camera", [], build_error="RuntimeError: no camera"), _node("lib:node:Note", [])],
    )
    module = _write(tmp_path, doc)
    index = LibraryIndex()

    assert index.ports("lib:node:Camera", module) is None
    assert index.ports("lib:node:Note", module) == []


def test_the_index_links_each_node_to_the_examples_that_use_it(tmp_path):
    doc = LibraryDoc("lib", "Lib", "1.0.0", "", [_node("lib:node:Blur", []), _node("lib:node:Sharpen", [])])
    examples = LibraryExamples(
        graphs=[ExampleGraph("blur.haywire", "Blur a clip", "", uses={"lib:node:Blur": ["image"]})],
        files=[ExampleFile("blur.haywire", 10), ExampleFile("assets/clip.mp4", 2048)],
        problems=[],
    )
    module = _write(tmp_path, doc, examples)

    index = LibraryIndex().file(module)

    assert index is not None
    assert index.examples["blur.haywire"].uses == {"lib:node:Blur": ["image"]}
    assert index.examples["blur.haywire"].label == "Blur a clip"
    assert {f.path: f.size for f in index.files} == {"blur.haywire": 10, "assets/clip.mp4": 2048}


def test_the_index_lists_each_adapter_as_the_types_it_converts_from_and_to(tmp_path):
    """Node search follows these pairs to find a port the dragged type reaches through adapters (#509)."""
    adapter = ComponentRecord(
        registry_key="lib:adapter:IntToFloat",
        kind="adapter",
        library_id="lib",
        label="Int to Float",
        description="",
        deprecation="",
        hidden=False,
        extra={"converts_from": "lib:type:INT", "converts_to": "lib:type:FLOAT", "priority": 0},
    )
    module = _write(tmp_path, LibraryDoc("lib", "Lib", "1.0.0", "", [adapter]))

    assert LibraryIndex().conversions([module]).converts(("INT",), ("FLOAT",)) is True


def test_the_index_lists_the_types_each_type_derives_from(tmp_path):
    """An edge passes a value into a port of a type it derives from, so search follows these too (#509)."""
    temperature = ComponentRecord(
        registry_key="lib:type:TEMPERATURE",
        kind="type",
        library_id="lib",
        label="Temperature",
        description="",
        deprecation="",
        hidden=False,
        extra={"parents": ["core:type:FLOAT"]},
    )
    module = _write(tmp_path, LibraryDoc("lib", "Lib", "1.0.0", "", [temperature]))

    assert LibraryIndex().conversions([module]).converts(("TEMPERATURE",), ("FLOAT",)) is True


def test_the_same_library_always_writes_the_same_text():
    """The CI docs gate fails on any diff, so the order components are found in must not matter."""
    nodes = [_node("lib:node:A", [_port("x", "inlet", "lib:type:T")]), _node("lib:node:B", [])]
    first = render_index(build_index(LibraryDoc("lib", "Lib", "1", "", nodes), IndexSource(), _NO_EXAMPLES))
    second = render_index(
        build_index(LibraryDoc("lib", "Lib", "1", "", nodes[::-1]), IndexSource(), _NO_EXAMPLES)
    )

    assert first == second


def test_the_source_names_the_declared_origin_the_release_tag_and_the_package_folder(tmp_path):
    package = tmp_path / "barn" / "haybale-x"
    module = package / "haybale_x"
    module.mkdir(parents=True)
    (module / "haybale.toml").write_text('name = "haybale-x"\norigin = "https://github.com/me/repo"\n')

    source = index_source(module, package, "1.2.3", tmp_path, "examples/haybale-x/")

    assert source == IndexSource(
        "https://github.com/me/repo", "v1.2.3", "barn/haybale-x", "examples/haybale-x/"
    )


@pytest.mark.parametrize("content", [None, "{not json", '{"schema": 999, "nodes": {}}'])
def test_a_library_without_a_readable_index_has_none(tmp_path, content):
    module = tmp_path / "haybale_x"
    (module / "docs").mkdir(parents=True)
    if content is not None:
        (module / INDEX_FILE).write_text(content)

    assert LibraryIndex().file(module) is None


def test_a_forgotten_library_is_read_again(tmp_path):
    """A library reload regenerates nothing, but its folder may hold a new index after ``haywire docs``."""
    first = LibraryDoc("lib", "Lib", "1", "", [_node("lib:node:A", [])])
    module = _write(tmp_path, first)
    index = LibraryIndex()
    assert index.ports("lib:node:B", module) is None

    second = LibraryDoc("lib", "Lib", "1", "", [_node("lib:node:B", [])])
    (module / INDEX_FILE).write_text(render_index(build_index(second, IndexSource(), _NO_EXAMPLES)))
    index.forget(module)

    assert index.ports("lib:node:B", module) == []
