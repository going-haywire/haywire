"""The *Examples* row of the Library Detail.

For an installed library the row downloads or updates its examples. For a library not installed
yet it lists the examples of the catalog row's release, read from the library index in the
library's repository (:func:`render_remote_examples`): the signal for deciding to install it.

For an installed library the row shows how many files the library's examples have, their size
and where they go (the library's folder of the project's Examples volume), and one action by
what the folder holds: *Download*, *Update* (after a confirm, since it overwrites), or a note
when the folder is up to date, holds a newer release or holds the author's own examples.
Component Detail then lists the examples on disk.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from nicegui import background_tasks, run, ui

from haywire.api import Refusal
from haywire.api.workbench import ExampleDownload, ExamplesState, confirm_modal, example_download, hui
from haywire.core.library.haybale import Haybale
from haywire.core.marketstall.locate import link_form, resolve_row_path
from haywire.core.marketstall.row_index import example_url, fetch_row_index

logger = logging.getLogger(__name__)


def render_examples_row(library_folder: str, on_done: Callable[[], None]) -> None:
    """Draw the *Examples* row for the installed library in module folder *library_folder*.

    Draws nothing when the library has no examples to download (see
    :func:`haywire.api.workbench.example_download`). *on_done* runs after a download, so the
    caller can redraw.
    """
    download = example_download(library_folder) if library_folder else None
    if download is None:
        return
    files = len(download.files)
    summary = f"{files} file{'s' if files != 1 else ''} · {_size(download.total_size)}"
    with ui.row().classes("items-center gap-2 mt-1 flex-wrap").mark("library-examples"):
        hui.hint("Examples")
        hui.hint(summary).tooltip(str(download.folder))
        _render_action(download, on_done)


def render_remote_examples(row: Haybale) -> None:
    """Draw the *Examples* row for *row*, a library not installed: the examples of its release.

    The library index is fetched in the background (cached; see
    :func:`haywire.core.marketstall.row_index.fetch_row_index`); each example links to its
    graph in the repository at the row's release. When the index cannot be read the row links
    the library's example folder (``examples_path``) instead, and draws nothing without one.
    """
    container = ui.column().classes("gap-0 mt-1").mark("library-remote-examples")
    with container, ui.row().classes("items-center gap-2"):
        hui.hint("Examples")
        ui.spinner(size="xs")
    # A draw cannot await; the fetch runs as its own task.
    background_tasks.create(_fill_remote(row, container), name=f"remote-examples-{row.name}")


async def _fill_remote(row: Haybale, container: ui.column) -> None:
    index = await run.io_bound(fetch_row_index, row)
    try:
        container.clear()
        with container:
            if index is None:
                _render_folder_link(row)
                return
            examples = sorted(index.examples.values(), key=lambda example: example.path)
            if not examples:
                return
            with ui.row().classes("items-center gap-2"):
                hui.hint("Examples")
                hui.hint(f"{len(examples)} in v{index.version}")
            for example in examples:
                label = example.label or example.path
                url = example_url(index, example.path)
                with (
                    ui.row()
                    .classes("items-center gap-1 pl-2")
                    .mark(f"library-remote-example-{example.path}")
                ):
                    item = (
                        ui.link(label, url, new_tab=True).classes("text-xs hw-text-accent")
                        if url
                        else hui.hint(label)
                    )
                    if example.description:
                        item.tooltip(example.description)
    except RuntimeError:
        # The editor redrew or closed while the index was fetched; its container is gone.
        logger.debug("showing the examples of %s failed", row.name, exc_info=True)


def _render_folder_link(row: Haybale) -> None:
    """The bare link to the library's example folder, when its index cannot be read."""
    path = row.examples_path
    href = resolve_row_path(row, path, form=link_form(path)) if path else None
    if not href:
        return
    with ui.row().classes("items-center gap-1"):
        hui.hint("Examples")
        with ui.link(target=href, new_tab=True):
            ui.icon(hui.icon.open_external, size="14px").classes("hw-text-accent").tooltip(href)


def _render_action(download: ExampleDownload, on_done: Callable[[], None]) -> None:
    state = download.state
    if state is ExamplesState.ABSENT:
        hui.button("Download", on_click=lambda: _start(download, on_done)).mark("library-examples-download")
        return
    if state is ExamplesState.OLDER:
        stamp = download.stamp
        old = stamp.version if stamp is not None else "?"
        hui.button(
            f"Update ({old} → {download.version})",
            on_click=lambda: _confirm_update(download, old, on_done),
        ).mark("library-examples-update")
        return
    notes = {
        ExamplesState.CURRENT: "In this project",
        ExamplesState.NEWER: "A newer release's examples are already there",
        ExamplesState.OWN: "Your own examples",
    }
    hui.hint(notes[state]).mark(f"library-examples-{state.value}")


def _confirm_update(download: ExampleDownload, old: str, on_done: Callable[[], None]) -> None:
    confirm_modal(
        title="Update examples",
        message=(
            f"Replace the examples of {download.library} {old} with {download.version}? "
            "Changes you made to them are lost."
        ),
        confirm_label="Update",
        danger=True,
        on_confirm=lambda: _start(download, on_done),
    )


def _start(download: ExampleDownload, on_done: Callable[[], None]) -> None:
    # A click handler cannot await; the download runs as its own task.
    background_tasks.create(_download(download, on_done), name=f"examples-{download.library}")


async def _download(download: ExampleDownload, on_done: Callable[[], None]) -> None:
    notification = ui.notification(
        f"Downloading the examples of {download.library}…", spinner=True, timeout=None
    )
    try:
        await run.io_bound(download.run)
    except Refusal as refusal:
        notification.dismiss()
        ui.notify(refusal.message, type="negative", multi_line=True)
        return
    notification.dismiss()
    ui.notify(f"The examples of {download.library} are in {_display(download.folder)}", type="positive")
    on_done()


def _size(size: int) -> str:
    value = float(size)
    for unit in ("bytes", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{int(value)} {unit}" if unit == "bytes" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} bytes"


def _display(folder: Path) -> str:
    return f"{folder.parent.name}/{folder.name}"
