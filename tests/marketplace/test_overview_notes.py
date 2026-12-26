"""The Library Detail's Notes tab shows the page the row's ``notes`` names (#527)."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Callable
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_marketplace.editors._overview_notes import render_installed_notes, render_remote_notes

pytestmark = pytest.mark.integration


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


async def _open(user: User, draw: Callable[[], None]) -> None:
    @ui.page("/")
    def page() -> None:
        draw()

    await user.open("/")


@pytest.mark.anyio
async def test_an_installed_library_shows_its_notes_and_opens_them(user: User, tmp_path: Path) -> None:
    notes = tmp_path / "NOTES.md"
    notes.write_text("# Field notes", encoding="utf-8")
    opened: list[Path] = []
    await _open(user, lambda: render_installed_notes(notes, opened.append))

    await user.should_see("Field notes")
    user.find(marker="library-notes-open").click()
    assert opened == [notes]


@pytest.mark.anyio
async def test_a_notes_page_not_written_yet_still_opens(user: User, tmp_path: Path) -> None:
    """The CodeEditor opens a path that does not exist in a new tab and creates it on Save."""
    notes = tmp_path / "NOTES.md"
    opened: list[Path] = []
    await _open(user, lambda: render_installed_notes(notes, opened.append))

    await user.should_see(marker="library-notes-missing")
    user.find(marker="library-notes-open").click()
    assert opened == [notes]


@pytest.mark.anyio
async def test_with_no_way_to_open_them_the_notes_offer_no_action(user: User, tmp_path: Path) -> None:
    """Below the CodeEditor's tier (admin, #657) the Library Detail passes no ``open_file``."""
    notes = tmp_path / "NOTES.md"
    notes.write_text("# Field notes", encoding="utf-8")
    await _open(user, lambda: render_installed_notes(notes, None))

    await user.should_see("Field notes")
    await user.should_not_see(marker="library-notes-open")


@pytest.mark.anyio
async def test_a_library_not_installed_shows_its_fetched_notes(user: User) -> None:
    await _open(user, lambda: render_remote_notes("# Field notes", loading=False, origin=""))

    await user.should_see("Field notes")
    await user.should_not_see(marker="library-notes-open")  # nothing here to edit


@pytest.mark.anyio
async def test_notes_still_being_fetched_show_neither_page_nor_absence(user: User) -> None:
    await _open(user, lambda: render_remote_notes(None, loading=True, origin=""))

    await user.should_not_see(marker="library-notes")
    await user.should_not_see(marker="library-notes-missing")


@pytest.mark.anyio
async def test_notes_that_could_not_be_fetched_say_so(user: User) -> None:
    await _open(
        user, lambda: render_remote_notes(None, loading=False, origin="https://github.com/acme/repo")
    )

    await user.should_see(marker="library-notes-missing")
