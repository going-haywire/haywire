"""The *Notes* tab of the Library Detail: the page a library's ``notes`` key names (#527).

``notes`` names the author's page beside the generated ``OVERVIEW.md``, never in its place
(#526). The tab shows when the row declares it. For an installed library the page is read from
its module folder (:func:`render_installed_notes`), and the tab offers to open it in the
CodeEditor, which also opens a page not written yet. For a library not installed the page is
fetched from the row's module directory at the row's release
(:meth:`~haybale_marketplace.states.marketplace_state.MarketplaceState.fetch_notes`) and shown
by :func:`render_remote_notes`.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from nicegui import ui

from haywire.api.workbench import hui


def render_installed_notes(path: Path, open_file: Callable[[Path], None] | None) -> None:
    """Draw the notes page at *path*, with an action that passes *path* to *open_file*.

    The page need not exist: the action opens it in a new tab of the CodeEditor, which
    creates it on Save. With *open_file* ``None`` (a principal below the CodeEditor's tier)
    there is no action.
    """
    if open_file is not None:
        with ui.row().classes("w-full justify-end"):
            hui.button(
                "Open in CodeEditor", icon=hui.icon.edit_document, on_click=lambda: open_file(path)
            ).mark("library-notes-open")
    if path.is_file():
        ui.markdown(path.read_text(encoding="utf-8")).classes("w-full").mark("library-notes")
    else:
        ui.label(f"{path.name} is not written yet.").classes("hw-text-muted italic text-sm").mark(
            "library-notes-missing"
        )


def render_remote_notes(text: str | None, *, loading: bool, origin: str) -> None:
    """Draw the fetched notes page *text* of a library not installed, or a spinner while *loading*.

    A page that could not be fetched (*text* None once loaded) shows a note and, when the row
    names one, a link to the repository *origin*.
    """
    if loading:
        with ui.row().classes("items-center gap-2"):
            ui.spinner(size="sm")
            ui.label("Loading notes…").classes("text-sm hw-text-muted")
        return
    if text:
        ui.markdown(text).classes("w-full").mark("library-notes")
        return
    ui.label("The notes page could not be fetched.").classes("hw-text-muted text-sm italic").mark(
        "library-notes-missing"
    )
    if origin:
        ui.link("View source repository →", origin, new_tab=True).classes("text-xs hw-text-accent mt-1")
