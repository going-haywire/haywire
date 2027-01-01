"""The label hierarchy, heading, section label, subject and hint, comes from ``hui``, not hand-set classes.

Design guide §3.6: each role is a class of the shell stylesheet and a ``hui`` helper, and the
helper is how it is drawn; §4.6: ``hui.indented`` and ``hui.box`` carry ``hw-indented`` and
``hw-box``. A label with a hand-written heading style drifts from the others the moment one of
them changes, which is how five heading styles came to exist: the two source scans fail on one.
The helpers are drawn on a page under NiceGUI's user simulation and read back by their classes
and style; a subject's ``tone`` is from ``hui.subject``'s docstring.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.ui import elements as hui
from tests.ui.panel.on_form import draw_form

_REPO = Path(__file__).resolve().parents[3]

# A ui.label styled as a heading or section label by hand. Spans lines, so a
# .classes( call split over several is read whole.
_HAND_HEADING = re.compile(
    r"""ui\.label\((?:[^()]|\([^()]*\))*\)\s*\.classes\(\s*["'][^"']*"""
    r"""\b(uppercase|tracking-wid\w*|font-semibold|text-base|text-lg|text-xl|text-2xl)\b"""
)

# Display and page-title tiers of §3.1, and a demo page that is not app UI.
_ALLOWED = {
    ("packages/haywire-core/src/haywire/ui/app/shell.py", "text-lg"),
    ("packages/haywire-core/src/haywire/ui/components/popup/popup.py", "text-2xl"),
    ("barn/haybale-marketplace/haybale_marketplace/editors/library_overview_editor.py", "text-2xl"),
}


def _ui_sources() -> list[Path]:
    """Every UI source outside the canvas (skins, node widgets); visiongraph is a symlinked other repo."""
    return [
        path
        for path in (*_REPO.glob("barn/*/*/**/*.py"), *_REPO.glob("packages/*/src/**/*.py"))
        if "haybale-visiongraph" not in path.parts
        and not {"skins", "skin", "widgets"} & set(path.parts)
        and path.name != "elements.py"
    ]


@pytest.mark.unit
def test_no_ui_code_styles_a_heading_by_hand() -> None:
    sources = _ui_sources()
    assert len(sources) > 100, "the scan found no sources"
    hits = []
    for path in sources:
        text = path.read_text(encoding="utf-8")
        rel = path.relative_to(_REPO).as_posix()
        for match in _HAND_HEADING.finditer(text):
            if (rel, match.group(1)) in _ALLOWED:
                continue
            hits.append(f"{rel}:{text.count(chr(10), 0, match.start()) + 1} ({match.group(1)})")

    assert not hits, f"hand-styled heading, use hui.heading / hui.section_label: {hits}"


# A ui.label given the hint look by hand: text-xs in a muted or dim colour.
_LABEL_CLASSES = re.compile(
    r"""ui\.label\((?:[^()]|\((?:[^()]|\([^()]*\))*\))*\)\s*\.classes\(\s*"([^"]*)"\s*\)"""
)

# A bold key label.
_HINT_ALLOWED = {
    "packages/haywire-core/src/haywire/ui/errors/haywire_exception.py",
}


@pytest.mark.unit
def test_no_ui_code_styles_a_hint_by_hand() -> None:
    sources = _ui_sources()
    assert len(sources) > 100, "the scan found no sources"
    hits = []
    for path in sources:
        rel = path.relative_to(_REPO).as_posix()
        if rel in _HINT_ALLOWED:
            continue
        text = path.read_text(encoding="utf-8")
        for match in _LABEL_CLASSES.finditer(text):
            classes = set(match.group(1).split())
            if "text-xs" in classes and classes & {"hw-text-dim", "hw-text-muted"}:
                hits.append(f"{rel}:{text.count(chr(10), 0, match.start()) + 1}")

    assert not hits, f"hand-styled hint, use hui.hint: {hits}"


@pytest.mark.unit
@pytest.mark.anyio
@pytest.mark.parametrize(
    ("draw", "classes"),
    [
        (lambda: hui.heading("Review"), {"hw-heading"}),
        (lambda: hui.section_label("Version"), {"hw-section-label"}),
        (lambda: hui.subject("numpy-tools"), {"hw-subject"}),
        (lambda: hui.subject("numpy-tools", mono=True), {"hw-subject", "font-mono"}),
        (lambda: hui.hint("Nothing is written yet."), {"hw-hint"}),
        (hui.indented, {"hw-indented"}),
        (hui.box, {"hw-box"}),
    ],
    ids=["heading", "section label", "subject", "mono subject", "hint", "indented", "box"],
)
async def test_each_tier_carries_its_class(user: User, draw, classes: set[str]) -> None:
    drawn: list[ui.element] = []
    await draw_form(user, lambda: drawn.append(draw()))
    (element,) = drawn

    assert classes <= set(element.classes)


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_section_label_keeps_its_text_as_written(user: User) -> None:
    """The stylesheet uppercases it; the text stays readable, for a screen reader and a copy."""
    labels: list[ui.label] = []
    await draw_form(user, lambda: labels.append(hui.section_label("Version")))

    assert labels[0].text == "Version"


@pytest.mark.unit
@pytest.mark.anyio
async def test_a_subjects_tone_replaces_the_body_colour(user: User) -> None:
    labels: list[ui.label] = []
    await draw_form(user, lambda: labels.append(hui.subject("+ numpy-tools", tone="--hw-positive")))

    assert labels[0].style["color"] == "var(--hw-positive) !important"
