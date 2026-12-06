"""The ``haywire`` command line — one module per subcommand.

Each subcommand module exposes a single ``register(subparsers)`` function
that adds its parser, its flags, and — via ``set_defaults(handler=...)`` —
the function to run. :func:`build_parser` iterates :data:`SUBCOMMANDS`, and
:func:`haywire_studio.app.main` dispatches through whatever handler argparse
leaves on the parsed namespace, so adding another subcommand means adding one
module and one entry here; ``app.py`` is never touched again.

Every command and argument has a ``help`` text: the generated CLI reference
(``scripts/generate_reference.py``) is built from this parser, and its
``--check`` fails on a missing one.

Handlers return a process exit code and take the parsed ``Namespace``. They
never call :func:`sys.exit` themselves, which keeps them callable from
tests without catching ``SystemExit``.

The split from :mod:`haywire_studio.packaging` is by *role*: argument
parsing, prompting and exit codes live here; the domain logic they drive
lives there.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from typing import Protocol

from haywire_studio.cli import (
    authcmd,
    deps,
    docs,
    farmhandcmd,
    init,
    networkcmd,
    rename,
    securitycmd,
    share,
    sslcmd,
    studiocmd,
    user,
    verify,
    volumescmd,
)


class _SubcommandModule(Protocol):
    """The shape every module in this package satisfies."""

    def register(self, subparsers: argparse._SubParsersAction) -> None: ...


SUBCOMMANDS: Sequence[_SubcommandModule] = (
    init,
    share,
    rename,
    deps,
    docs,
    verify,
    user,
    authcmd,
    sslcmd,
    networkcmd,
    farmhandcmd,
    studiocmd,
    securitycmd,
    volumescmd,
)


def build_parser() -> argparse.ArgumentParser:
    """Return the parser of the ``haywire`` command: its top-level flag and every subcommand.

    Building it imports no studio code beyond the subcommand modules, so tools that read
    the command line (the CLI reference) can call it without starting anything.
    """
    parser = argparse.ArgumentParser(
        prog="haywire",
        description="Haywire visual programming system. With no command, run the studio in this terminal.",
    )
    # The one top-level flag: it belongs to the no-command launch, which has no subparser of its own.
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="Do not open a browser window on startup (headless/server use).",
    )
    subparsers = parser.add_subparsers(dest="command")
    for subcommand in SUBCOMMANDS:
        subcommand.register(subparsers)
    return parser


__all__ = ["SUBCOMMANDS", "build_parser"]
