"""Save as Example: save an open graph into the example folder of one of the project's libraries.

The dialog asks for the library (preselected only when the project has one) and a name, and saves
to ``<examples_path>/<name>.haywire``, the folder the library ships its examples from; it shows the
target as the Examples volume names it (``Examples:<haybale-name>/<name>.haywire``) and where that
is. After the save the graph is checked as ``haywire docs`` and the share preflight check it: what it places
must come from the library and its dependencies, and every file it refers to must travel with
the library (its own folder of the Examples volume, a library's volume). The problems are
listed; the file stays. The same dialog opens from the warning a later save leaves on the
graph's haystack row (:func:`show_travel_problems`).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable
from pathlib import Path

from nicegui import ui

from haywire.api.workbench import ExampleTarget, confirm_modal, hui
from haywire.ui.components.popup import Popup

logger = logging.getLogger(__name__)

_SUFFIX = ".haywire"
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_. -]*$")


def example_file_name(name: str) -> str | None:
    """Return the file name for the example *name* (``.haywire`` added), or ``None`` when it is not one.

    A name is letters, digits, ``_``, ``.``, ``-`` and spaces, starting with a letter or digit;
    it never names a folder.
    """
    name = name.strip()
    if name.endswith(_SUFFIX):
        name = name[: -len(_SUFFIX)]
    if not name or not _NAME_RE.match(name):
        return None
    return name + _SUFFIX


def open_save_as_example_dialog(
    *,
    targets: list[ExampleTarget],
    graph_name: str,
    save_fn: Callable[[Path], bool],
    on_success: Callable[[Path], None] | None = None,
) -> Popup:
    """Open the Save as Example dialog for the project's libraries *targets* (at least one).

    Args:
        targets: The libraries the example can belong to, from ``example_targets``.
        graph_name: The graph's name, the name's starting value.
        save_fn: Saves the graph to the given path; returns whether it did.
        on_success: Called with the path after a save.
    """
    by_label = {target.label: target for target in targets}
    popup = Popup(title="Save as Example", width="360px", closable=True, escape_close=True)
    with popup:
        # With several libraries nothing is preselected: a quick Save would put the example in the wrong one.
        only = targets[0].label if len(targets) == 1 else None
        library = ui.select(list(by_label), value=only, label="Library").classes("w-full")
        library.props("dense")
        library.mark("save-example-library")
        if len(targets) == 1:
            library.set_visibility(False)
        name = ui.input("Name", value=(graph_name or "example").strip()).classes("w-full")
        name.props("dense autofocus")
        name.mark("save-example-name")
        target_hint = hui.hint("").classes("font-mono break-all").mark("save-example-target")
        where_hint = hui.hint("").classes("font-mono break-all")

        def _target() -> Path | None:
            file_name = example_file_name(name.value or "")
            chosen = by_label.get(library.value)
            return chosen.folder / file_name if file_name and chosen is not None else None

        def _show_target() -> None:
            path = _target()
            chosen = by_label.get(library.value)
            where_hint.set_text(str(path) if path is not None else "")
            if path is not None and chosen is not None:
                # The address the example's own files use: its library's folder of the Examples volume.
                target_hint.set_text(f"Examples:{chosen.haybale_name}/{path.name}")
            elif library.value is None:
                target_hint.set_text("Pick the library the example belongs to")
            else:
                target_hint.set_text("Name: letters, digits, _ . - and spaces")
            save.set_enabled(path is not None)

        def _confirm() -> None:
            path = _target()
            chosen = by_label.get(library.value)
            if path is None or chosen is None:
                return
            popup.close()
            if path.exists():
                confirm_modal(
                    title="Overwrite example?",
                    message=f'"{path.name}" already exists in {chosen.label}\'s examples. Overwrite it?',
                    confirm_label="Overwrite",
                    danger=True,
                    on_confirm=lambda: _save(chosen, path, save_fn, on_success),
                )
                return
            _save(chosen, path, save_fn, on_success)

        name.on("keydown.enter", _confirm)
        with hui.action_row().classes("mt-2"):
            ui.button("Cancel", on_click=popup.close).props("flat dense")
            save = ui.button("Save", on_click=_confirm).props("flat dense")
            save.style("color: var(--hw-positive);")
            save.mark("save-example-confirm")
        library.on_value_change(lambda _: _show_target())
        name.on_value_change(lambda _: _show_target())
        _show_target()
    popup.open()
    return popup


def _save(
    target: ExampleTarget,
    path: Path,
    save_fn: Callable[[Path], bool],
    on_success: Callable[[Path], None] | None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if not save_fn(path):
        ui.notify("Save failed — check the path and try again", type="negative")
        return
    ui.notify(f"Saved as an example of {target.label}: {path.name}", type="positive", position="top-right")
    if on_success is not None:
        on_success(path)
    try:
        problems = target.check(path)
    except (OSError, ValueError) as exc:
        logger.warning("Could not check the example %s: %s", path, exc)
        return
    if problems:
        show_travel_problems(path, problems, target.label)


def show_travel_problems(path: Path, problems: list[str], library: str = "") -> Popup:
    """Open the dialog listing why the example at *path* would not work where its library is installed.

    Args:
        path: The saved example.
        problems: One line per problem, from the example check.
        library: The library's display name; "its library" when empty.
    """
    popup = Popup(title="This example would not travel", width="480px", closable=True, escape_close=True)
    with popup:
        hui.hint(
            f"Saved to {path}. Someone who installs {library or 'its library'} would miss what these "
            "lines name; haywire docs reports them and sharing the library refuses them."
        )
        with ui.column().classes("w-full gap-1 mt-2").mark("save-example-problems"):
            for problem in problems:
                ui.label(problem).classes("text-sm")
        with hui.action_row().classes("mt-2"):
            ui.button("OK", on_click=popup.close).props("flat dense")
    popup.open()
    return popup
