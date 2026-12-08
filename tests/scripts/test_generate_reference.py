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
    "fixpkg/api/workbench.py": '''
        """The provisional API."""

        from __future__ import annotations

        from fixpkg.ui.panel import Panel

        __all__ = ["Panel"]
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


def test_case_collisions_and_shared_pages(ref: gen.Reference) -> None:
    assert _entry(ref, "Settings").page == "Settings.md"
    assert _entry(ref, "settings").page == "settings-function.md"
    assert _entry(ref, "Node").page == "Node.md"
    assert _entry(ref, "node").page == "node-function.md"
    assert _entry(ref, "FLOAT").kind == "type"
    assert _entry(ref, "IType").kind == "class"
    assert set(gen.render(ref)) >= {"index.md", "constants.md", "types.md", "Node.md", "Panel.md"}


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


def test_write_pages_refuses_a_folder_with_other_files(tmp_path: Path) -> None:
    out = tmp_path / "api"
    out.mkdir()
    (out / "keep.png").write_bytes(b"")

    with pytest.raises(SystemExit):
        gen.write_pages({"index.md": "# x\n"}, out)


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
