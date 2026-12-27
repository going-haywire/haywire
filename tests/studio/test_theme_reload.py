"""An open page takes on the new class of its active theme when the theme's file is saved (#404), and
the merged themes after each pick (#722), whichever page or thread made the pick (#729).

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
  a batch that touches neither active theme changes nothing on the page;
- #722: after a pick, in either order, the page shows what a fresh page shows, the workbench
  theme's tokens with the node theme's over them; a token the picked themes leave out keeps no
  earlier pick's value.
- #729 and the theme canon's *Rules*: a pick reaches every open page, each a window of a session
  of its own, also when it is made off the event loop, as an agent's tool or a hand-edited
  settings file makes one.
"""

from __future__ import annotations

import asyncio
import logging
import shutil
import sys
import textwrap
import threading
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing import User

from haywire.core.library.identity import LibraryIdentity
from haywire.core.registry.events import FileChangeEvent, FileEventType
from tests.studio.real_shell import open_studio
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


def _node(name: str, node_bg: str, extra: str = "") -> str:
    return f"""
from haywire.api import BaseTheme, theme


@theme(theme_type="node", label="{name}")
class {name}(BaseTheme):
    node_bg = "{node_bg}"
    {extra}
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
    """Workbench themes ``Live`` and ``Other``, node themes ``Nodes`` and ``Bright``; two of them picked.

    ``Live`` and ``Nodes`` are picked. ``Bright`` also sets ``node_border``, which ``Nodes`` leaves
    out. Taken out again after the test, and the picks reset.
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
        "bright": _node("Bright", "#9e9e9e", extra='node_border = "#121212"'),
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
        settings.reset_global(WORKBENCH)
        settings.reset_global(NODE)
        registry.remove_folder(str(folder), identity)
        # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
        for name in [m for m in list(sys.modules) if m == package or m.startswith(package + ".")]:
            del sys.modules[name]
        sys.path.remove(str(tmp_path))


@pytest.fixture
async def open_second_window(studio_user, studio) -> AsyncIterator[Callable[[], Awaitable[User]]]:
    """Open a second window: a page of its own, its shell over another session of the studio.

    Its shell is cleaned up after the test, as ``HaywireApp.on_client_deleted`` does for a closed window.
    """
    drawn: list[Any] = []

    async def open_() -> User:
        window = User(studio_user.http_client)
        await open_studio(window, studio, drawn, session=studio.new_session(), path="/second")
        return window

    yield open_
    for shell in drawn:
        shell.cleanup()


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


def _record_threads(user: Any) -> list[int]:
    """Record from now on the thread each script is sent to the page from."""
    client = user.client
    assert client is not None
    threads: list[int] = []
    send = client.run_javascript

    def run_javascript(code: str, *, timeout: float = 1.0) -> Any:
        threads.append(threading.get_ident())
        return send(code, timeout=timeout)

    client.run_javascript = run_javascript
    return threads


def _pick(user: Any, studio: Any, key: str, registry_key: str) -> None:
    """Pick a theme as the theme picker does: write its setting."""
    # Made from the picking page's context, as the theme picker's click is.
    with user:
        studio.library_service.get_settings_registry().set_global(key, registry_key)


def _last_word(scripts: list[str], token: str) -> str:
    """The last script the page was sent that names ``token``: the one whose write the page keeps."""
    named = [script for script in scripts if token in script]
    return named[-1] if named else ""


async def _comes_to_keep(scripts: list[str], token: str, value: str) -> bool:
    """Whether the page's last word on ``token`` comes to name ``value``."""
    return await eventually(lambda: value in _last_word(scripts, token))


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


async def test_a_node_pick_after_a_workbench_pick_keeps_the_workbench_pick(
    studio_user, studio, themes, open_shell
):
    await open_shell()
    scripts = _record_scripts(studio_user)

    _pick(studio_user, studio, WORKBENCH, themes.key("Other"))
    _pick(studio_user, studio, NODE, themes.key("Bright"))

    assert await eventually(lambda: "#9e9e9e" in _last_word(scripts, "--hw-node-bg")), "Bright's node_bg"
    assert "#c3c3c3" in _last_word(scripts, "--hw-bg-page"), "Other's bg_page"


async def test_a_workbench_pick_after_a_node_pick_keeps_the_node_themes_tokens_on_top(
    studio_user, studio, themes, open_shell
):
    await open_shell()
    scripts = _record_scripts(studio_user)

    _pick(studio_user, studio, NODE, themes.key("Bright"))
    _pick(studio_user, studio, WORKBENCH, themes.key("Other"))

    assert await eventually(lambda: "#c3c3c3" in _last_word(scripts, "--hw-bg-page")), "Other's bg_page"
    node_bg = _last_word(scripts, "--hw-node-bg")
    assert "#9e9e9e" in node_bg, "Bright's node_bg"
    assert "#000001" not in node_bg, "the workbench theme's node_bg"


async def test_a_node_pick_leaves_no_token_of_the_node_theme_before(studio_user, studio, themes, open_shell):
    """``Nodes`` sets no ``node_border``, so ``Bright``'s must not stay on the page after the switch."""
    await open_shell()
    _pick(studio_user, studio, NODE, themes.key("Bright"))
    scripts = _record_scripts(studio_user)

    _pick(studio_user, studio, NODE, themes.key("Nodes"))

    assert await eventually(lambda: "#e5e5e5" in _last_word(scripts, "--hw-node-bg")), "Nodes' node_bg"
    border = _last_word(scripts, "--hw-node-border")
    assert border, "the page was told about node_border"
    assert "#121212" not in border, "Bright's node_border"


async def test_a_cleaned_up_shell_writes_no_pick_to_its_page(studio_user, studio, themes, open_shell):
    """A closed window's shell must stop hearing theme picks (#728)."""
    shell = await open_shell()
    shell.cleanup()
    scripts = _record_scripts(studio_user)

    _pick(studio_user, studio, WORKBENCH, themes.key("Other"))
    _pick(studio_user, studio, NODE, themes.key("Bright"))

    assert studio.library_service.get_settings_registry().resolve(WORKBENCH)[0] == themes.key("Other")
    # A shell hears a pick inside ``set_global``: a write it made is recorded by now.
    assert [s for s in scripts if "--hw-" in s] == []


async def test_a_cleaned_up_shell_logs_no_error_for_a_pick_made_off_its_page(
    studio, themes, open_shell, caplog
):
    """A pick with no page to write to, an agent's for one, finds no closed window's shell (#728)."""
    shell = await open_shell()
    shell.cleanup()

    with caplog.at_level(logging.ERROR, logger="haywire.ui.app.shell"):
        studio.library_service.get_settings_registry().set_global(WORKBENCH, themes.key("Other"))
        studio.library_service.get_settings_registry().set_global(NODE, themes.key("Bright"))

    assert studio.library_service.get_settings_registry().resolve(NODE)[0] == themes.key("Bright")
    assert [r for r in caplog.records if r.name == "haywire.ui.app.shell"] == []


async def test_a_workbench_pick_on_one_page_is_written_to_every_open_page(
    studio_user, studio, themes, open_shell, open_second_window
):
    await open_shell()
    second = await open_second_window()
    here, there = _record_scripts(studio_user), _record_scripts(second)

    _pick(studio_user, studio, WORKBENCH, themes.key("Other"))

    for scripts in (here, there):
        assert await _comes_to_keep(scripts, "--hw-bg-page", "#c3c3c3")
        node_bg = _last_word(scripts, "--hw-node-bg")
        assert "#e5e5e5" in node_bg, "Nodes' node_bg, over the workbench theme's"
        assert "#000001" not in node_bg, "the workbench theme's node_bg"


async def test_a_node_pick_on_one_page_is_written_to_every_open_page(
    studio_user, studio, themes, open_shell, open_second_window
):
    await open_shell()
    second = await open_second_window()
    here, there = _record_scripts(studio_user), _record_scripts(second)

    _pick(studio_user, studio, NODE, themes.key("Bright"))

    for scripts in (here, there):
        assert await _comes_to_keep(scripts, "--hw-node-bg", "#9e9e9e")
        assert "#a1a1a1" in _last_word(scripts, "--hw-bg-page"), "Live's bg_page"


async def test_a_pick_made_off_the_event_loop_is_written_to_every_open_page(
    studio_user, studio, themes, open_shell, open_second_window
):
    """As an agent's tool or a reloaded settings file writes the setting: on a thread of its own.

    Each page is written from the event loop's thread: NiceGUI's clients are not safe to change from
    another thread, and the pick's signal redraws the session's editors.
    """
    await open_shell()
    second = await open_second_window()
    here, there = _record_scripts(studio_user), _record_scripts(second)
    threads = [_record_threads(studio_user), _record_threads(second)]
    settings = studio.library_service.get_settings_registry()

    await asyncio.to_thread(settings.set_global, WORKBENCH, themes.key("Other"))
    await asyncio.to_thread(settings.set_global, NODE, themes.key("Bright"))

    for scripts in (here, there):
        assert await _comes_to_keep(scripts, "--hw-node-bg", "#9e9e9e")
        assert "#c3c3c3" in _last_word(scripts, "--hw-bg-page"), "Other's bg_page"
    assert all(threads), "each page was written to"
    assert {ident for page in threads for ident in page} == {threading.get_ident()}
