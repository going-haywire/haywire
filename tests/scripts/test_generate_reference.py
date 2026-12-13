"""Tests for scripts/generate_reference.py: the API reference, the ADR index and the CLI reference."""

from __future__ import annotations

import argparse
import textwrap
from pathlib import Path

import pytest

from scripts import generate_reference as gen

pytestmark = pytest.mark.unit

FILES = {
    "fixpkg/__init__.py": '"""A fixture package."""\n',
    "fixpkg/core/__init__.py": "",
    "fixpkg/core/types.py": '''
        """Datatypes."""

        from __future__ import annotations


        class IType:
            """Base of every datatype."""

            def to_dict(self) -> dict:
                """Return the value as a dict."""
                return {}


        class FLOAT(IType):
            """A decimal number."""

            def to_dict(self) -> dict:
                return {"value": 0.0}
        ''',
    "fixpkg/core/node.py": '''
        """Nodes."""

        from __future__ import annotations


        class _Ports:
            """Port handling, shared by nodes."""

            def value(self, id: str) -> float:
                """Return a port's value.

                Raises:
                    KeyError: If no port has this id.
                """
                return 0.0


        class Base:
            """A public base class."""

            def base_method(self) -> None:
                """Do the base thing."""


        class Node(_Ports, Base):
            """A node: ports and a worker.

            Subclass it::

                class Add(Node):
                    pass

            Args:
                label: The name shown on the node.
            """

            def __init__(self, label: str = "node") -> None:
                self.label = label

            @property
            def title(self) -> str:
                """The title shown in the header."""
                return self.label

            @property
            def size(self) -> int:
                return 1

            def worker(self, factor: float, *, strict: bool = False) -> int:
                """Run once per frame.

                Args:
                    factor: How much to scale, from 0 to 1.
                    strict: Fail instead of clamping.

                Returns:
                    The number of values written.

                Raises:
                    ValueError: If ``factor`` is out of range.
                """
                return 0

            def undocumented(self) -> None:
                pass


        def node(label: str) -> object:
            """Register a class as a node."""
            return object()


        def settings() -> None:
            pass


        class Settings:
            """A settings bag."""


        #: The default label.
        DEFAULT_LABEL = "node"
        UNDOCUMENTED = 3
        ''',
    "fixpkg/ui/panel.py": '''
        """Panels, in a folder without __init__.py."""

        from __future__ import annotations


        class Panel:
            """A panel."""
        ''',
    "fixpkg/api/__init__.py": '''
        """The stable API."""

        from __future__ import annotations

        from fixpkg.core.node import DEFAULT_LABEL, UNDOCUMENTED, Base, Node, Settings, node, settings
        from fixpkg.core.types import FLOAT, IType

        __all__ = [
            # Node
            "Base",
            "Node",
            "node",
            # Settings (all of fixpkg.core.node)
            "Settings",
            "settings",
            # Types
            "FLOAT",
            "IType",
            "DEFAULT_LABEL",
            "UNDOCUMENTED",
        ]
        ''',
    "fixpkg/ui/kit/__init__.py": '''
        """Widgets."""

        from __future__ import annotations

        from fixpkg.ui.kit.picker import picker
        ''',
    "fixpkg/ui/kit/picker.py": '''
        """The picker, in a module named like its function."""

        from __future__ import annotations


        def picker() -> None:
            """Pick one thing."""
        ''',
    "fixpkg/api/workbench.py": '''
        """The provisional API."""

        from __future__ import annotations

        from fixpkg.ui import kit
        from fixpkg.ui.panel import Panel

        __all__ = ["Panel", "kit"]
        ''',
}


@pytest.fixture
def ref(tmp_path: Path) -> gen.Reference:
    for rel, text in FILES.items():
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(textwrap.dedent(text).lstrip("\n"), encoding="utf-8")
    source = gen.Source(
        package="fixpkg",
        search_path=tmp_path,
        repo_root=tmp_path,
        modules=(
            gen.ApiModule("fixpkg.api", "stable"),
            gen.ApiModule("fixpkg.api.workbench", "provisional"),
        ),
    )
    return gen.load(source, "1.2.3")


def _entry(ref: gen.Reference, name: str) -> gen.Entry:
    return next(e for e in ref.entries if e.name == name)


def test_index_lists_every_name_with_kind_stability_and_summary(ref: gen.Reference) -> None:
    index = gen.render(ref)["index.md"]

    assert "serve: product" in index
    assert "| [`Node`](Node.md) | class | stable | A node: ports and a worker. |" in index
    assert "| [`node`](node-function.md) | function | stable | Register a class as a node. |" in index
    assert "| [`FLOAT`](types.md#float) | type | stable | A decimal number. |" in index
    assert (
        "| [`DEFAULT_LABEL`](constants.md#default_label) | constant | stable | The default label. |" in index
    )
    assert "| [`Panel`](Panel.md) | class | provisional | A panel. |" in index


def test_index_groups_names_by_the_comments_in_all(ref: gen.Reference) -> None:
    index = gen.render(ref)["index.md"]

    assert index.index("### Node") < index.index("[`Node`]") < index.index("### Settings")
    assert "### Settings\n" in index  # the parenthesis of the comment is dropped


def test_case_collisions_and_shared_pages(ref: gen.Reference) -> None:
    assert _entry(ref, "Settings").page == "Settings.md"
    assert _entry(ref, "settings").page == "settings-function.md"
    assert _entry(ref, "Node").page == "Node.md"
    assert _entry(ref, "node").page == "node-function.md"
    assert _entry(ref, "FLOAT").kind == "type"
    assert _entry(ref, "IType").kind == "class"
    assert set(gen.render(ref)) >= {"index.md", "constants.md", "types.md", "Node.md", "Panel.md"}


def test_class_page_has_signature_parameters_members_and_source(ref: gen.Reference) -> None:
    page = gen.render(ref)["Node.md"]

    assert "`from fixpkg.api import Node` · class · [stable]" in page
    assert "class Node(_Ports, Base)\nNode(label: str = 'node')" in page
    assert "- **`label`** (`str`, default `'node'`): The name shown on the node." in page
    assert "```python\nclass Add(Node):\n    pass\n```" in page
    assert "https://github.com/going-haywire/haywire/blob/v1.2.3/fixpkg/core/node.py#L" in page

    worker = page[page.index("### worker") :]
    assert "def worker(factor: float, *, strict: bool = False) -> int" in worker
    assert "- **`factor`** (`float`): How much to scale, from 0 to 1." in worker
    assert "- **`strict`** (`bool`, default `False`): Fail instead of clamping." in worker
    assert "- `int`: The number of values written." in worker
    assert "- `ValueError`: If `factor` is out of range." in worker

    assert "### title" in page
    assert "*Property.*" in page
    value = page[page.index("### value") :]
    assert "*Defined on `_Ports`.*" in value
    assert "From [`Base`](Base.md): `base_method`." in page


def test_workbench_page_is_provisional(ref: gen.Reference) -> None:
    page = gen.render(ref)["Panel.md"]

    assert "`from fixpkg.api.workbench import Panel` · class · [provisional]" in page
    assert "fixpkg/ui/panel.py#L" in page


def test_a_module_page_lists_a_function_named_like_its_module(ref: gen.Reference) -> None:
    """`from .picker import picker` binds the name to the function, not to the module."""
    page = gen.render(ref)["kit.md"]

    assert "| `picker` | function | Pick one thing. |" in page


def test_type_page_takes_the_inherited_docstring(ref: gen.Reference) -> None:
    page = gen.render(ref)["types.md"]

    assert "## FLOAT" in page
    assert "Inherited from [`IType`](IType.md): `to_dict`." not in page  # overridden, so its own member
    assert "Members: `to_dict`." in page


def test_check_reports_missing_docstrings_once(ref: gen.Reference) -> None:
    missing = gen.missing_docstrings(ref)

    assert sorted(m.split(" ")[0] for m in missing) == [
        "fixpkg.api.Node.size",
        "fixpkg.api.Node.undocumented",
        "fixpkg.api.UNDOCUMENTED",
        "fixpkg.api.settings",
    ]


def test_md_text_turns_rest_into_markdown() -> None:
    text = "Use ``x`` and :class:`Thing`::\n\n    run(x)\n\nThen <name>/file."

    assert gen.md_text(text) == "Use `x` and `Thing`:\n\n```python\nrun(x)\n```\n\nThen `<name>`/file."


def test_write_pages_refuses_a_folder_with_other_files(tmp_path: Path) -> None:
    out = tmp_path / "api"
    out.mkdir()
    (out / "keep.png").write_bytes(b"")

    with pytest.raises(SystemExit):
        gen.write_pages({"index.md": "# x\n"}, out)


def _adr(folder: Path, name: str, status: str, title: str, extra: str = "") -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(
        f"---\nname: x\ndescription: x\nstatus: {status}\n{extra}level: framework\n---\n\n# {title}\n",
        encoding="utf-8",
    )


def test_adr_index_lists_number_title_status_and_successor(tmp_path: Path) -> None:
    adrs = tmp_path / "adr"
    _adr(adrs, "0001-first.md", "superseded-in-part by ADR-0002", "The first")
    _adr(adrs, "0002-second.md", "accepted", "The second | with a pipe")
    _adr(adrs, "0003-third.md", "accepted", "The third", extra="supersedes: ADR-0002 (section x)\n")
    (adrs / "index.md").write_text("# not an ADR\n", encoding="utf-8")

    index = gen.adr_index(adrs)

    assert "| [0001](0001-first.md) | The first | superseded in part | [0002](0002-second.md) |" in index
    assert (
        "| [0002](0002-second.md) | The second \\| with a pipe | accepted | [0003](0003-third.md) |" in index
    )
    assert "| [0003](0003-third.md) | The third | accepted |  |" in index
    assert "not an ADR" not in index


def test_generate_writes_the_api_folder_and_the_adr_index(ref: gen.Reference, tmp_path: Path) -> None:
    docs = tmp_path / "docs"
    _adr(docs / "adr", "0001-first.md", "accepted", "The first")

    pages, adrs = gen.generate(ref.source, docs, "v1.2.3")

    assert (pages, adrs) == (len(gen.render(ref)), 1)
    assert (docs / "reference" / "api" / "Node.md").is_file()
    assert "[0001](0001-first.md)" in (docs / "adr" / "index.md").read_text(encoding="utf-8")


# -- CLI reference -------------------------------------------------------------------


def _cli_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tool", description="A tool. With no command, it waits.")
    parser.add_argument("--quiet", action="store_true", help="Print nothing.")
    commands = parser.add_subparsers(dest="command")
    run = commands.add_parser("run", aliases=["r"], help="Run | a job")
    run.add_argument("target", nargs="?", help="Folder to run in, <name> by default")
    run.add_argument("--timeout", type=float, default=30.0, help="Seconds to wait (default: %(default)s).")
    run.add_argument("--mode", choices=["fast", "safe"], default="safe", help="How to run")
    run.add_argument("--tag", action="append", default=[], metavar="TAG", help="Add a_tag, repeatable.")
    run.add_argument("--secret", help=argparse.SUPPRESS)
    jobs = commands.add_parser("jobs", help="Manage jobs")
    actions = jobs.add_subparsers(dest="jobs_command", required=True)
    add = actions.add_parser("add", help="Add a job")
    add.add_argument("name")
    actions.add_parser("prune")
    commands.add_parser("index", help="Build the index")
    return parser


def test_read_cli_walks_commands_arguments_defaults_and_choices() -> None:
    root = gen.read_cli(_cli_parser())

    assert root.name == "tool"
    assert root.description == "A tool. With no command, it waits."
    assert [c.name for c in root.walk()] == [
        "tool",
        "tool run",
        "tool jobs",
        "tool jobs add",
        "tool jobs prune",
        "tool index",
    ]
    run = root.subcommands[0]
    assert run.summary == "Run | a job"
    assert run.usage.startswith("usage: tool run [-h]")
    assert [(a.invocation, a.default, a.choices) for a in run.arguments] == [
        ("[target]", "", ()),
        ("--timeout TIMEOUT", "30.0", ()),
        ("--mode MODE", "safe", ("fast", "safe")),
        ("--tag TAG", "", ()),
    ]
    assert run.arguments[1].help == "Seconds to wait (default: 30.0)."
    assert [(a.invocation, a.default) for a in root.arguments] == [("--quiet", "")]


def test_missing_help_names_each_command_and_argument_without_one() -> None:
    assert gen.missing_help(gen.read_cli(_cli_parser())) == [
        "tool jobs add name (argument)",
        "tool jobs prune (command)",
    ]


def test_cli_index_lists_every_command_linked_to_its_page_or_section() -> None:
    pages = gen.render_cli(gen.read_cli(_cli_parser()), "v1.2.3")

    assert set(pages) == {"index.md", "run.md", "jobs.md", "index-command.md"}
    index = pages["index.md"]
    assert "serve: product" in index
    assert "| `--quiet` |  | Print nothing. |" in index
    assert "| [`tool run`](run.md) | Run \\| a job |" in index
    assert "| [`tool jobs add`](jobs.md#tool-jobs-add) | Add a job |" in index
    assert "| [`tool index`](index-command.md) | Build the index |" in index
    assert "`v1.2.3`" in index


def test_cli_command_page_has_usage_arguments_and_a_section_per_subcommand() -> None:
    pages = gen.render_cli(gen.read_cli(_cli_parser()), "v1.2.3")

    run = pages["run.md"]
    assert "| `[target]` |  | Folder to run in, `<name>` by default |" in run
    assert "| `--mode MODE` | `safe` | How to run. Choices: `fast`, `safe`. |" in run
    assert "| `--tag TAG` |  | Add a\\_tag, repeatable. |" in run
    assert "--secret" not in run
    jobs = pages["jobs.md"]
    assert "| [`tool jobs prune`](#tool-jobs-prune) |  |" in jobs
    assert "## tool jobs add\n\nAdd a job\n\n```text\nusage: tool jobs add [-h] name\n```" in jobs


def test_generate_cli_writes_the_cli_folder(tmp_path: Path) -> None:
    docs = tmp_path / "docs"

    assert gen.generate_cli(_cli_parser(), docs, "1.2.3") == 4
    assert (docs / "reference" / "cli" / "jobs.md").is_file()
    assert "`v1.2.3`" in (docs / "reference" / "cli" / "index.md").read_text(encoding="utf-8")


def test_the_haywire_parser_reads_and_renders() -> None:
    root = gen.read_cli(gen.cli_parser())
    pages = gen.render_cli(root, "v0.0.0")

    assert root.name == "haywire"
    assert len(pages) == len(root.subcommands) + 1
