"""A library's example graphs, read from their saved files without loading them (#489)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from haywire.core.graph.base import BaseGraph
from haywire.core.graph.editor import Editor
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.library.examples import (
    ExampleGraph,
    ExampleShelf,
    allowed_libraries,
    example_problems,
    example_targets,
    examples_folder,
    read_example,
    scan_examples,
)
from haywire.core.volumes import EXAMPLES_KEY, PROJECT_KEY, VolumePath

BEGIN = "haybale-core:node:BeginPlayEventNode"
PRINT = "haybale-core:node:PrintNode"
LIST_FILES = "haybale-core:node:ListFilesNode"


def _saved_example(
    path: Path,
    library_system: Any,
    folder_value: VolumePath | None = None,
    listed: list[VolumePath] | None = None,
) -> Path:
    """Save a real graph: Begin Play wired to Print, and List Files inside a group.

    *listed* is left on List Files' ``files`` outlet, as a run would.
    """
    graph = BaseGraph("Example", validation_scheduler=SyncScheduler())
    begin: Any = graph.create_node_wrapper(BEGIN, position=(0.0, 0.0))
    printer: Any = graph.create_node_wrapper(PRINT, position=(200.0, 0.0))
    graph.create_edge_wrapper(begin.node_id, "exec", printer.node_id, "exec")
    lister: Any = graph.create_node_wrapper(LIST_FILES, position=(400.0, 0.0))
    if folder_value is not None:
        lister.node.ports["folder"].set_value(folder_value)
    if listed is not None:
        lister.node.ports["files"].set_value(listed)
    from haywire.barn.builtin.nodes.graph_node import GraphNode
    from haywire.barn.builtin.nodes.subgraph_io import SubgraphInputNode, SubgraphOutputNode

    host_id, reason = Editor(graph, library_system.get_node_factory()).collapse_to_group(
        [lister.node_id],
        GraphNode.class_identity.registry_key,
        SubgraphInputNode.class_identity.registry_key,
        SubgraphOutputNode.class_identity.registry_key,
    )
    assert host_id is not None, reason
    path.parent.mkdir(parents=True, exist_ok=True)
    assert graph.save_to_file(str(path))
    return path


@pytest.mark.integration
def test_an_example_lists_the_nodes_it_places_and_the_ports_it_wires(tmp_path, library_system):
    folder = tmp_path / "examples" / "haybale-x"
    file = _saved_example(folder / "intro" / "blur.haywire", library_system)

    example = read_example(file, folder)

    assert example.path == "intro/blur.haywire"
    assert example.uses[BEGIN] == ["exec"]
    assert example.uses[PRINT] == ["exec"]
    # List Files sits inside the group: subgraphs count.
    assert LIST_FILES in example.uses
    assert "haybale-core" in example.libraries


@pytest.mark.integration
def test_an_example_records_the_locations_its_nodes_store(tmp_path, library_system):
    folder = tmp_path / "examples" / "haybale-x"
    stored = VolumePath(EXAMPLES_KEY, "haybale-x/assets/clips")
    file = _saved_example(folder / "blur.haywire", library_system, folder_value=stored)

    example = read_example(file, folder)

    assert example.volume_paths == [(EXAMPLES_KEY, "haybale-x/assets/clips")]


@pytest.mark.integration
def test_a_path_a_run_left_on_an_outlet_is_not_a_location_the_example_refers_to(tmp_path, library_system):
    """A graph whose last run listed other files failed the check until run again (#635)."""
    folder = tmp_path / "examples" / "haybale-x"
    stored = VolumePath(EXAMPLES_KEY, "haybale-x/assets/clips")
    stale = [VolumePath(PROJECT_KEY, "media/old.png")]
    file = _saved_example(folder / "blur.haywire", library_system, folder_value=stored, listed=stale)

    example = read_example(file, folder)

    assert example.volume_paths == [(EXAMPLES_KEY, "haybale-x/assets/clips")]


def test_an_example_takes_its_label_and_description_from_the_graph_metadata(tmp_path):
    folder = tmp_path / "ex"
    folder.mkdir()
    file = folder / "a.haywire"
    file.write_text('{"meta": {"values": {"label": "Blur a clip", "description": "Blurs."}}, "nodes": {}}')

    example = read_example(file, folder)

    assert (example.label, example.description) == ("Blur a clip", "Blurs.")


def test_scanning_lists_every_file_and_reports_a_graph_it_cannot_read(tmp_path):
    folder = tmp_path / "ex"
    (folder / "assets").mkdir(parents=True)
    (folder / "good.haywire").write_text('{"nodes": {}}')
    (folder / "broken.haywire").write_text("{not json")
    (folder / "assets" / "clip.mp4").write_bytes(b"12345")
    (folder / ".gitignore").write_text("*\n")
    (folder / "outputs").mkdir()
    (folder / "outputs" / "result.png").write_bytes(b"png")
    (folder / "outputs" / "copy.haywire").write_text('{"nodes": {}}')

    graphs, files, problems = scan_examples(folder)

    assert [g.path for g in graphs] == ["good.haywire"]
    assert {f.path: f.size for f in files}["assets/clip.mp4"] == 5
    assert ".gitignore" not in {f.path for f in files}
    # What a graph wrote travels with no index, share or download (#635).
    assert not any(f.path.startswith("outputs/") for f in files)
    assert len(problems) == 1
    assert "broken.haywire" in problems[0]


def _library(tmp_path: Path, dependencies: list[str], examples_path: str = "") -> tuple[Path, Path]:
    package = tmp_path / "barn" / "haybale-x"
    module = package / "haybale_x"
    module.mkdir(parents=True)
    deps = ", ".join(f'"{d}"' for d in dependencies)
    (package / "pyproject.toml").write_text(f'[project]\nname = "haybale-x"\ndependencies = [{deps}]\n')
    declared = f'examples_path = "{examples_path}"\n' if examples_path else ""
    (module / "haybale.toml").write_text(f'name = "haybale-x"\n{declared}')
    return package, module


def test_an_example_may_use_its_library_its_dependencies_and_the_builtin_library(tmp_path):
    package, _ = _library(tmp_path, ["haywire-core>=0.6", "haybale_core>=0.6"])
    allowed = allowed_libraries("haybale-x", package)
    example = ExampleGraph(
        "a.haywire",
        "",
        "",
        uses={
            "haybale-x:node:Blur": [],
            "haybale-core:node:PrintNode": [],
            "haywire-core:node:RerouteNode": [],
            "haybale-audio:node:AudioMixerNode": [],
        },
    )

    problems = example_problems(example, "haybale-x", allowed)

    assert len(problems) == 1
    assert "haybale-audio" in problems[0]


@pytest.mark.parametrize(
    ("volume", "relative", "travels"),
    [
        (EXAMPLES_KEY, "haybale-x/assets/clip.mp4", True),
        (EXAMPLES_KEY, "haybale-y/assets/clip.mp4", False),
        ("haybale-models:volume:models", "yolo.pt", True),
        (PROJECT_KEY, "media/clip.mp4", False),
        ("user:volume:scans", "a.png", False),
    ],
)
def test_an_example_refers_only_to_locations_that_exist_where_the_library_is_installed(
    volume, relative, travels
):
    example = ExampleGraph("a.haywire", "", "", volume_paths=[(volume, relative)])

    problems = example_problems(example, "haybale-x", {"haybale_x"})

    assert (problems == []) is travels


def test_the_example_folder_is_the_declared_path_else_the_library_folder_of_examples(tmp_path):
    _, module = _library(tmp_path, [])
    assert examples_folder(tmp_path, module, "haybale-x") is None
    (tmp_path / "examples" / "haybale-x").mkdir(parents=True)
    assert examples_folder(tmp_path, module, "haybale-x") == tmp_path / "examples" / "haybale-x"

    _, declared_module = _library(tmp_path / "other", [], examples_path="demos/x/")
    (tmp_path / "other" / "demos" / "x").mkdir(parents=True)
    assert (
        examples_folder(tmp_path / "other", declared_module, "haybale-x")
        == tmp_path / "other" / "demos" / "x"
    )


@pytest.mark.parametrize(("present", "travels"), [(True, True), (False, False)])
def test_a_path_into_the_library_folder_must_name_a_file_that_is_there(tmp_path, present, travels):
    """A file left out of assets/ would be missing for everyone who downloads the examples (#505)."""
    folder = tmp_path / "examples" / "haybale-x"
    (folder / "assets").mkdir(parents=True)
    if present:
        (folder / "assets" / "clip.mp4").write_bytes(b"x")
    example = ExampleGraph("a.haywire", "", "", volume_paths=[(EXAMPLES_KEY, "haybale-x/assets/clip.mp4")])

    problems = example_problems(example, "haybale-x", {"haybale_x"}, folder)

    assert (problems == []) is travels


@pytest.mark.parametrize("relative", ["haybale-x/outputs/upscaled.png", "haybale-x/outputs/run/a.png"])
def test_a_path_into_the_outputs_folder_need_not_exist(tmp_path, relative):
    """A graph writes its outputs there; nothing ships them (#635)."""
    folder = tmp_path / "examples" / "haybale-x"
    folder.mkdir(parents=True)
    example = ExampleGraph("a.haywire", "", "", volume_paths=[(EXAMPLES_KEY, relative)])

    assert example_problems(example, "haybale-x", {"haybale_x"}, folder) == []


def test_only_the_libraries_own_outputs_folder_is_accepted(tmp_path):
    """Another library's outputs folder does not exist where this library is installed."""
    folder = tmp_path / "examples" / "haybale-x"
    folder.mkdir(parents=True)
    example = ExampleGraph("a.haywire", "", "", volume_paths=[(EXAMPLES_KEY, "haybale-y/outputs/a.png")])

    assert example_problems(example, "haybale-x", {"haybale_x"}, folder) != []


@pytest.mark.integration
def test_the_shelf_reads_a_folder_again_once_a_file_in_it_changed(tmp_path, library_system):
    """Component Detail lists a new example without haywire docs (#505)."""
    folder = tmp_path / "examples" / "haybale-x"
    _saved_example(folder / "a.haywire", library_system)
    shelf = ExampleShelf()
    assert [graph.path for graph in shelf.graphs(folder)] == ["a.haywire"]

    _saved_example(folder / "deep" / "b.haywire", library_system)

    assert [graph.path for graph in shelf.graphs(folder)] == ["a.haywire", "deep/b.haywire"]


@pytest.mark.integration
def test_a_library_below_the_project_barn_is_a_target_for_saving_an_example(library_system, project_root):
    targets = example_targets(library_system.get_library_registry(), project_root)

    example = next(target for target in targets if target.library == "haybale-example")
    assert example.folder == project_root / "examples" / "haybale-example"
    assert example.haybale_name == "haybale-example"


@pytest.mark.integration
def test_a_project_without_a_barn_has_no_target_for_saving_an_example(library_system, tmp_path):
    assert example_targets(library_system.get_library_registry(), tmp_path) == []


def test_an_example_carries_its_metadata(tmp_path):
    folder = tmp_path / "examples" / "haybale-x"
    folder.mkdir(parents=True)
    meta = {"label": "Blur", "description": "Blurs a clip.", "author": "Ada", "version": "2.1"}
    (folder / "blur.haywire").write_text(json.dumps({"meta": {"values": meta}, "nodes": {}}))

    example = read_example(folder / "blur.haywire", folder)

    assert (example.label, example.description, example.author, example.version) == (
        "Blur",
        "Blurs a clip.",
        "Ada",
        "2.1",
    )
