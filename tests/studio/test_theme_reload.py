"""An open page takes on the new class of its active theme when the theme's file is saved (#404).

The studio's real shell is drawn for a real session (``real_shell.py``). The themes are a library of
the test's own, scanned into the session's theme registry from a folder under ``tmp_path`` and
picked through the settings the theme picker writes, ``workbench.theme`` and
``ui.node.default.skin.studio_node_theme``. A theme's file is rewritten and reported as the file
watcher reports a save (``_save``). The browser is outside the process (CS-V3), so what the page is
told is read where the server hands it a script: the client's ``run_javascript``, as
``tests/graph_editor/real_editor.record_browser`` does.

The expected values come from:

- the theme classes the test writes: a token's value is the one its class sets;
- #404 and ``docs/architecture/hot-reload/hot-reload-arch.md``: a reloaded class of the active
  workbench or node theme is applied on an open page at once, without a pick or a page load;
  a batch that touches neither active theme changes nothing on the page.
"""

from __future__ import annotations

import asyncio
import shutil
import sys
import textwrap
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.events import FileChangeEvent, FileEventType
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

WORKBENCH = "workbench.theme"
NODE = "ui.node.default.skin.studio_node_theme"

_INIT = '''\
"""A library of the test's own: its ``Library`` names the library each of its themes belongs to."""

from haywire.core.library.identity import LibraryIdentity


class Library:
    class_identity = LibraryIdentity(
        name={name!r}, label={name!r}, folder_path={folder!r}, module_name={name!r}
    )
'''


def _workbench(name: str, bg_page: str) -> str:
    return f"""
from haywire.api import BaseTheme, theme


@theme(theme_type="workbench", label="{name}")
class {name}(BaseTheme):
    bg_page = "{bg_page}"
    node_bg = "#000001"
"""


def _node(name: str, node_bg: str) -> str:
    return f"""
from haywire.api import BaseTheme, theme


@theme(theme_type="node", label="{name}")
class {name}(BaseTheme):
    node_bg = "{node_bg}"
"""


@dataclass
class ThemeLibrary:
    """A library's themes in the session's ``ThemeRegistry``, scanned from its ``themes`` folder."""

    registry: Any  # haywire.ui.themes.registry.ThemeRegistry
    identity: LibraryIdentity
    folder: Path

    def key(self, name: str) -> str:
        return f"{self.identity.name}:theme:{name}"


def _save(library: ThemeLibrary, stem: str, source: str) -> None:
    """Rewrite the library's module ``<stem>.py`` and report it as the file watcher reports a save."""
    path = library.folder / f"{stem}.py"
    path.write_text(textwrap.dedent(source))
    # A rewrite within the same second must not be read back from the compiled copy.
    shutil.rmtree(library.folder / "__pycache__", ignore_errors=True)
    library.registry.event_dispatcher(
        FileChangeEvent(
            file_path=str(path),
            event_type=FileEventType.MODIFIED,
            library_identity=library.identity,
            timestamp=0.0,
        )
    )


@pytest.fixture
def themes(studio, studio_user, tmp_path) -> Iterator[ThemeLibrary]:
    """Workbench themes ``Live`` and ``Other`` and node theme ``Nodes``; ``Live`` and ``Nodes`` picked.

    Taken out again after the test, and the picks reset.
    """
    from haywire.ui.themes.registry import ThemeRegistry

    package = f"haybale_themetest_{uuid.uuid4().hex[:12]}"
    package_dir = tmp_path / package
    folder = package_dir / "themes"
    folder.mkdir(parents=True)
    (package_dir / "__init__.py").write_text(_INIT.format(name=package, folder=str(package_dir)))
    (folder / "__init__.py").write_text("")
    for stem, source in {
        "live": _workbench("Live", "#a1a1a1"),
        "other": _workbench("Other", "#c3c3c3"),
        "nodes": _node("Nodes", "#e5e5e5"),
    }.items():
        (folder / f"{stem}.py").write_text(textwrap.dedent(source))
    sys.path.insert(0, str(tmp_path))
    identity = LibraryIdentity(
        name=package, label=package, folder_path=str(package_dir), module_name=package
    )
    registry = studio.library_service.injector.get(ThemeRegistry)
    registry.add_folder(str(folder), identity)
    library = ThemeLibrary(registry=registry, identity=identity, folder=folder)
    settings = studio.library_service.get_settings_registry()
    settings.set_global(WORKBENCH, library.key("Live"))
    settings.set_global(NODE, library.key("Nodes"))
    try:
        yield library
    finally:
        # The page's shell hears the reset; it writes to its page, so the page's context is entered.
        with studio_user:
            settings.reset_global(WORKBENCH)
            settings.reset_global(NODE)
        registry.remove_folder(str(folder), identity)
        for name in [m for m in sys.modules if m == package or m.startswith(package + ".")]:
            del sys.modules[name]
        sys.path.remove(str(tmp_path))


def _record_scripts(user: Any) -> list[str]:
    """Record from now on each script the server sends the page to run."""
    client = user.client
    assert client is not None
    scripts: list[str] = []
    send = client.run_javascript

    def run_javascript(code: str, *, timeout: float = 1.0) -> Any:
        scripts.append(code)
        return send(code, timeout=timeout)

    client.run_javascript = run_javascript
    return scripts


def _told(scripts: list[str], token: str, value: str) -> bool:
    """Whether a script the page was sent names ``token`` and ``value``."""
    return any(token in script and value in script for script in scripts)


async def test_a_reloaded_active_workbench_theme_is_applied_on_the_open_page(
    studio_user, studio, themes, open_shell
):
    await open_shell()
    assert studio.session.context.active_workbench_theme_key == themes.key("Live"), "the page shows Live"
    scripts = _record_scripts(studio_user)

    _save(themes, "live", _workbench("Live", "#b2b2b2"))

    assert await eventually(lambda: _told(scripts, "--hw-bg-page", "#b2b2b2"))


async def test_a_reloaded_active_node_theme_is_applied_on_the_open_page(
    studio_user, studio, themes, open_shell
):
    await open_shell()
    scripts = _record_scripts(studio_user)

    _save(themes, "nodes", _node("Nodes", "#f6f6f6"))

    assert await eventually(lambda: _told(scripts, "--hw-node-bg", "#f6f6f6"))


async def test_a_reloaded_workbench_theme_keeps_the_active_node_themes_tokens_on_top(
    studio_user, studio, themes, open_shell
):
    """The active node theme wins over the workbench's node tokens, as on a fresh page."""
    await open_shell()
    scripts = _record_scripts(studio_user)

    _save(themes, "live", _workbench("Live", "#b2b2b2"))

    assert await eventually(lambda: _told(scripts, "--hw-bg-page", "#b2b2b2"))
    (script,) = [s for s in scripts if "#b2b2b2" in s]
    assert "#e5e5e5" in script, "the node theme's node_bg"
    assert "#000001" not in script, "the workbench theme's node_bg"


async def test_a_reloaded_inactive_theme_leaves_the_page_as_it_was(studio_user, studio, themes, open_shell):
    await open_shell()
    scripts = _record_scripts(studio_user)

    _save(themes, "other", _workbench("Other", "#d4d4d4"))

    assert themes.registry.get_workbench(themes.key("Other")).to_css_vars()["--hw-bg-page"] == "#d4d4d4"
    # Before a negative assertion: give a write the shell queued on the loop a turn to run.
    await asyncio.sleep(0.05)
    assert [s for s in scripts if "--hw-" in s] == []
