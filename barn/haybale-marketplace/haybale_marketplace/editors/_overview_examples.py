"""The *Examples* row of the Library Detail: download or update an installed library's examples.

The row shows how many files the library's examples have, their size and where they go (the
library's folder of the project's Examples volume), a button that moves the Examples volume to
another folder for this project (``VolumeSettings.examples_location``), and one action by what
the folder holds:
*Download*, *Update* (after a confirm, since it overwrites), or a note when the folder is up to
date, holds a newer release or holds the author's own examples. Component Detail then lists the
examples on disk.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from nicegui import background_tasks, run, ui

from haywire.api import Refusal, VolumeError, VolumePath, resolve_volume_path, volume_path_of
from haywire.api.workbench import (
    ExampleDownload,
    ExamplesState,
    VolumeSettings,
    confirm_modal,
    example_download,
    hui,
)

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
        hui.icon_action(
            hui.icon.folder_open,
            tooltip=f"The Examples volume is {download.folder.parent}. Move it…",
            on_click=lambda: _choose_location(download, on_done),
        ).mark("library-examples-location")
        _render_action(download, on_done)


def _choose_location(download: ExampleDownload, on_done: Callable[[], None]) -> None:
    """Let the user pick the folder the project's Examples volume moves to."""

    def picked(path: VolumePath) -> None:
        try:
            folder = resolve_volume_path(path)
        except VolumeError as exc:
            ui.notify(str(exc), type="negative")
            return
        VolumeSettings().examples_location = str(folder)
        ui.notify(f"The Examples volume is now {folder}", type="positive")
        on_done()

    # The page layout: the row whose button this is is drawn again after the move.
    with ui.context.client.layout:
        hui.volume_browser(
            title="Move the Examples volume",
            on_pick=picked,
            mode="folder",
            start=volume_path_of(download.folder.parent),
            confirm_label="Use this folder",
        )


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
