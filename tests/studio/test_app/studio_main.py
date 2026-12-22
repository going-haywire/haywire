"""A NiceGUI main file that builds the studio's app a test hands it, for ``user_simulation(main_file=...)``.

NiceGUI's user simulation runs a main file before it starts the app, so the studio's app
registers its startup, shutdown and page-deletion handlers as ``haywire studio`` does, and
NiceGUI runs them. ``main_file(build)`` keeps ``build`` and returns this file's path.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

build_app: Callable[[], None] | None = None  # set by main_file()


def main_file(build: Callable[[], None]) -> Path:
    """Keep ``build`` for the simulation to call, and return the path of this main file."""
    global build_app
    build_app = build
    return Path(__file__)


if __name__ == "__main__":
    from nicegui import ui

    from tests.studio.test_app import studio_main

    assert studio_main.build_app is not None, "main_file(build) was not called"
    studio_main.build_app()
    ui.run(storage_secret="simulated secret")
