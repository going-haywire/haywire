"""What a fitted path hands the browser: the path's text, its parts, and the full path as tooltip.

The line is drawn on a page under NiceGUI's user simulation and read back through its props.
What the browser makes of them, the cropped rendering, is ``test_path_fit_browser.py``'s.

The expected values come from the docstrings of ``haywire.ui.elements.path_fit`` (the stylesheet
is part of the studio's ``STATIC_CSS``; the script is sent once per page; until it runs a line
shows its full text), of ``FittedPath`` (the full path is the tooltip; ``set_text`` shows plain
text without one; showing what the line already shows changes nothing) and of ``parts_attr``
(``[anchor, separator, *parts]``); and from the design guide, §8.1a's rule on a file path.
"""

from __future__ import annotations

import json
import re
from pathlib import PurePath, PurePosixPath, PureWindowsPath

import pytest
from nicegui import ui
from nicegui.testing import User

from haywire.ui import elements as hui
from haywire.ui.elements.path_fit import FIT_CLASS, PARTS_ATTR, PATH_FIT_CSS, TEXT_ATTR, parts_attr
from tests.ui.panel.on_form import draw_form
from tests.ui.user_wait import eventually

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("path", "parts"),
    [
        (PurePosixPath("/Volumes/Ddrive/repo"), ["/", "/", "Volumes", "Ddrive", "repo"]),
        (PurePosixPath("graphs/foo.haywire"), ["", "/", "graphs", "foo.haywire"]),
        (PureWindowsPath("C:/Users/me/repo"), ["C:\\", "\\", "Users", "me", "repo"]),
    ],
    ids=["absolute", "relative", "windows"],
)
def test_the_parts_carry_the_anchor_the_separator_and_every_part(path: PurePath, parts: list[str]) -> None:
    assert json.loads(parts_attr(path)) == parts


async def _line(user: User, **kwargs) -> hui.FittedPath:
    lines: list[hui.FittedPath] = []
    await draw_form(user, lambda: lines.append(hui.fitted_path(**kwargs)))
    (line,) = lines
    return line


@pytest.mark.anyio
async def test_a_fitted_path_hands_over_its_parts_and_titles_the_full_path(user: User) -> None:
    path = PurePosixPath("/Volumes/Ddrive/haywire/haywire-repo")
    line = await _line(user, path=path)

    assert FIT_CLASS in line.classes
    assert line.props[TEXT_ATTR] == "/Volumes/Ddrive/haywire/haywire-repo"
    assert json.loads(line.props[PARTS_ATTR]) == ["/", "/", "Volumes", "Ddrive", "haywire", "haywire-repo"]
    assert line.props["title"] == "/Volumes/Ddrive/haywire/haywire-repo"
    assert line.path == path
    # Empty, so the stylesheet shows the text until the script has written the line.
    assert not line.default_slot.children


@pytest.mark.anyio
async def test_set_path_and_set_text_replace_what_is_shown(user: User) -> None:
    line = await _line(user, text="Untitled")
    assert (line.props[TEXT_ATTR], line.path) == ("Untitled", None)
    assert PARTS_ATTR not in line.props
    assert "title" not in line.props

    line.set_path(PurePosixPath("/a/b/c/d"))
    assert line.props[TEXT_ATTR] == "/a/b/c/d"
    assert json.loads(line.props[PARTS_ATTR]) == ["/", "/", "a", "b", "c", "d"]
    assert line.props["title"] == "/a/b/c/d"

    line.set_text("not saved")
    assert (line.props[TEXT_ATTR], line.path) == ("not saved", None)
    assert PARTS_ATTR not in line.props
    assert "title" not in line.props


@pytest.mark.anyio
@pytest.mark.parametrize("lines", [1, 3])
async def test_the_script_is_sent_once_per_page_however_many_lines(user: User, lines: int) -> None:
    """Every line needs the script; a page of three gets it once, as a page of one does.

    The browser records each script it is sent; a last one, sent once the page is drawn, marks
    the end of what drawing the page sent.
    """
    sent: list[str] = []
    user.javascript_rules[re.compile("(?s).*")] = lambda match: sent.append(match.group(0))

    @ui.page("/")
    def page() -> None:
        for i in range(lines):
            hui.fitted_path(PurePosixPath(f"/a/b/{i}"))

    await user.open("/")
    assert user.client is not None
    user.client.run_javascript("'the page is drawn'")

    assert await eventually(lambda: bool(sent) and sent[-1] == "'the page is drawn'")
    scripts = [code for code in sent[:-1] if FIT_CLASS in code]
    assert len(scripts) == 1


def test_the_stylesheet_ships_with_the_studio() -> None:
    from haywire.ui.app.shell import STATIC_CSS

    assert PATH_FIT_CSS in STATIC_CSS


@pytest.mark.anyio
async def test_showing_the_same_path_or_text_again_sends_nothing(user: User) -> None:
    """A caller may set the line on every refresh; only a change reaches the browser.

    ``update`` is what sends an element's change to the browser, the edge, so it is the one
    recorded.
    """
    line = await _line(user, path=PurePosixPath("/a/b/c/d"))
    updates: list[None] = []
    line.update = lambda: updates.append(None)  # type: ignore[method-assign]

    line.set_path(PurePosixPath("/a/b/c/d"))
    assert updates == []

    line.set_text("not saved")
    assert updates
    sent = len(updates)
    line.set_text("not saved")
    assert len(updates) == sent


@pytest.mark.anyio
async def test_set_path_after_set_text_of_the_same_string_still_sets_the_tooltip(user: User) -> None:
    line = await _line(user, text="/a")

    line.set_path(PurePosixPath("/a"))

    assert line.props["title"] == "/a"
    assert line.path == PurePosixPath("/a")
