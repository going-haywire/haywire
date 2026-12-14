"""The examples of the Library Detail: the *Examples* row in its header, and its *Examples* tab.

The header row downloads or updates an installed library's examples. It shows how many files
the library's examples have, their size and where they go (the library's folder of the
project's Examples volume), and one action by what the folder holds: *Download*, *Update*
(after a confirm, since it overwrites), or a note when the folder is up to date, holds a newer
release or holds the author's own examples. A library not installed has no such row: its
examples would place nodes nobody can run.

The *Examples* tab lists a library's example graphs, by label, file and description
(:func:`render_example_rows`). For a library not installed they come from its library index at
the catalog row's release (:func:`remote_examples`), and the rows are inert. For an installed
one they are what its release ships and what is on this machine (:func:`installed_examples`);
a click on one on this machine opens the graph-file menu (Load into Haystack, …).
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path

from nicegui import background_tasks, run, ui

from haywire.api import Refusal
from haywire.api.workbench import ExampleDownload, ExamplesState, confirm_modal, example_download, hui
from haywire.core.library.examples import LocalExample
from haywire.core.library.index import IndexFile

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


@dataclass(frozen=True)
class ExampleEntry:
    """One example graph of a library, as the *Examples* tab lists it.

    Attributes:
        path: The graph's path below the library's example folder, POSIX.
        file: The graph on this machine, or ``None``: its row is then inert.
    """

    path: str
    label: str
    description: str
    file: Path | None = None


def remote_examples(index: IndexFile | None) -> list[ExampleEntry]:
    """The examples of a library not installed, from its library index; none without one. By label."""
    if index is None:
        return []
    return _by_label(
        ExampleEntry(example.path, example.label or example.path, example.description)
        for example in index.examples.values()
    )


def installed_examples(index: IndexFile | None, local: list[LocalExample]) -> list[ExampleEntry]:
    """The examples of an installed library: those its release ships and those on this machine. By label.

    *index* is the library's own index (what its release ships), *local* the graphs in its
    example folder here (see ``NodeFactory.library_examples``). A graph on this machine is
    listed from its file, with the file; one only in the index has none.
    """
    entries = {
        example.graph.path: ExampleEntry(
            example.graph.path,
            example.graph.label or example.graph.path,
            example.graph.description,
            example.file,
        )
        for example in local
    }
    for example in index.examples.values() if index is not None else ():
        entries.setdefault(
            example.path, ExampleEntry(example.path, example.label or example.path, example.description)
        )
    return _by_label(entries.values())


def _by_label(entries: Iterable[ExampleEntry]) -> list[ExampleEntry]:
    return sorted(entries, key=lambda entry: (entry.label.lower(), entry.path))


def render_example_rows(entries: list[ExampleEntry], on_open: Callable[[Path, dict], None]) -> None:
    """Draw one row per example, like a component row: its label, its file, its description (wrapped).

    A row whose example is on this machine calls *on_open* with the file and the click's
    ``clientX`` / ``clientY`` on a click; any other row is inert.
    """
    for entry in entries:
        row = ui.row().classes("w-full px-3 py-2 rounded items-center")
        markers = [f"library-example-{entry.path}"]
        if entry.file is not None:
            row.classes("hw-list-item-hover cursor-pointer")
            row.on("click", lambda e, file=entry.file: on_open(file, e.args), ["clientX", "clientY"])
            markers.append("library-example-here")
        row.mark(*markers)
        with row, ui.column().classes("gap-0 min-w-0 flex-1"):
            ui.label(entry.label).classes("text-sm font-medium")
            hui.hint(entry.path).classes("font-mono")
            if entry.description:
                # Wrapped: an example's description is its explanation, often longer than a line.
                hui.hint(entry.description).classes("break-words")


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
