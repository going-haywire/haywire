"""Graph notices and the example warning on a graph's row in the Haystack editor.

A library posts a notice about an open graph through ``GraphAppState.post_notice``
(``docs/guides/graph-notices.md``, ADR 0069). The Haystack editor is the session's own, drawn in
its slot on a page (``real_haystack.py``); a test posts notices as a library does, clicks what the
row shows, and reads what the page holds.
"""

from __future__ import annotations

from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.notices import GraphNotice
from haybale_graph_editor.states.graph_app_state import GraphAppState
from haywire.api.workbench import hui
from haywire.core.access import AccessTier
from haywire.ui.components.popup.popup import Popup
from tests.haystack.real_haystack import open_haystack_editor, open_haystack_editors, saved
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


@pytest.fixture
def entry(haystack, tmp_path) -> Any:
    """A saved graph in the haystack, whose row the tests look at."""
    return saved(haystack, tmp_path / "graphs" / "a.haywire")


@pytest.fixture
def post(studio, entry) -> Any:
    """Post a notice on ``entry``'s graph as a library does: ``post("lib:a", "text", ...)``."""

    def post_notice(key: str, text: str, **fields: Any) -> None:
        notice = GraphNotice(key, text, **fields)
        studio.session.context.app_data[GraphAppState].post_notice(entry.binding_id, notice)

    return post_notice


def _marked(within: Any, mark: str) -> list[Any]:
    return [el for el in within.descendants() if el.props.get("data-hw-mark") == mark]


def _open_popup(user: Any) -> Popup:
    (popup,) = [el for el in user.client.elements.values() if isinstance(el, Popup) and el.is_open]
    return popup


def _click(user: Any, element: Any, event: str = "click") -> None:
    UserInteraction(user, {element}, None).trigger(event)


def _notices(user: Any, panel: Any) -> Popup:
    """Click the notice icon of the one row in ``panel`` that has one; return the popup it opens.

    The icon takes its click with ``.stop``, so the row behind it does not open the graph.
    """
    (button,) = _marked(panel, "graph-notice")
    _click(user, button, "click.stop")
    return _open_popup(user)


def _texts(within: Any) -> set[str]:
    return {el.text for el in within.descendants() if isinstance(el, ui.label)}


def _icon(button: Any) -> Any:
    (icon,) = [el for el in button.descendants() if isinstance(el, ui.icon)]
    return icon


def _dismiss_buttons(popup: Popup) -> list[Any]:
    return [
        el
        for el in popup.descendants()
        if isinstance(el, ui.button) and el.props.get("icon") == hui.icon.close
    ]


def _listed(user: Any, panel: Any) -> set[str]:
    """The notices the popup of the one row in ``panel`` lists; the popup is closed again."""
    popup = _notices(user, panel)
    texts = {
        text for icon in _marked(popup, "graph-notice-line-icon") for text in _texts(icon.parent_slot.parent)
    }
    popup.close()
    return texts


def _is_warning_coloured(icon: Any) -> bool:
    """Whether ``icon`` shows in the warning colour.

    It needs both classes: without ``hw-use-props-color`` the panel's rule dims the icon.
    """
    return {"hw-text-warning", "hw-use-props-color"} <= set(icon.classes)


# ---------------------------------------------------------------------------
# The icon on the row
# ---------------------------------------------------------------------------


async def test_a_notice_shows_on_its_graphs_row_in_every_window_and_goes_when_retracted(
    studio_user, studio, entry, post
):
    panels = await open_haystack_editors(studio_user, studio, [studio.session, studio.new_session()])
    assert [_marked(panel, "graph-notice") for panel in panels] == [[], []]

    post("lib:a", "Needs 2 models")

    assert await eventually(lambda: all(len(_marked(panel, "graph-notice")) == 1 for panel in panels))

    studio.session.context.app_data[GraphAppState].retract_notice(entry.binding_id, "lib:a")

    assert await eventually(lambda: not any(_marked(panel, "graph-notice") for panel in panels))


async def test_only_the_graph_the_notice_is_about_shows_it(studio_user, studio, haystack, post, tmp_path):
    saved(haystack, tmp_path / "graphs" / "other.haywire")
    post("lib:a", "Needs 2 models")

    panel = await open_haystack_editor(studio_user, studio)

    (button,) = _marked(panel, "graph-notice")
    (row,) = [
        el
        for el in panel.descendants()
        if str(el.props.get("data-testid", "")).startswith("haystack-entry:")
        and any(inner is button for inner in el.descendants())
    ]
    assert "a" in _texts(row)
    assert "other" not in _texts(row)


@pytest.mark.parametrize(
    ("posted", "shown"),
    [
        ([None], hui.icon.notice),
        (["model_training", "model_training"], "model_training"),
        (["model_training", None], hui.icon.notice),
    ],
    ids=["no icon", "one icon shared", "icons differ"],
)
async def test_the_row_shows_the_notices_icon_in_the_warning_colour(
    studio_user, studio, post, posted, shown
):
    """A notice's own icon, or the generic one (``GraphNotice.icon``).

    That several notices share the icon only when all name the same one is documented nowhere:
    that case characterizes the current behaviour.
    """
    for i, icon in enumerate(posted):
        post(f"lib:{i}", "text", icon=icon)

    panel = await open_haystack_editor(studio_user, studio)

    (button,) = _marked(panel, "graph-notice")
    assert _icon(button).props["name"] == shown
    assert _is_warning_coloured(_icon(button))


def test_a_notice_posted_while_no_loop_runs_is_kept(studio, entry, post):
    """No window is open to tell then: the row reads the store when one is drawn."""
    post("lib:a", "Needs 2 models")

    notices = studio.session.context.app_data[GraphAppState].notices(entry.binding_id)
    assert [notice.text for notice in notices] == ["Needs 2 models"]


# ---------------------------------------------------------------------------
# The popup
# ---------------------------------------------------------------------------


async def test_a_click_on_the_icon_lists_every_notice_with_its_icon(studio_user, studio, post):
    post("lib:a", "First line", icon="model_training")
    post("lib:b", "Second line")
    panel = await open_haystack_editor(studio_user, studio)

    popup = _notices(studio_user, panel)

    assert {"First line", "Second line"} <= _texts(popup)
    lines = _marked(popup, "graph-notice-line-icon")
    assert [el.props["name"] for el in lines] == ["model_training", hui.icon.notice]
    assert all(_is_warning_coloured(el) for el in lines)


@pytest.mark.parametrize(
    ("requires", "holds", "offered"),
    [
        (AccessTier.EDIT, AccessTier.OPERATE, False),
        (AccessTier.EDIT, AccessTier.EDIT, True),
        (AccessTier.OPERATE, AccessTier.OPERATE, True),
    ],
)
async def test_an_action_is_offered_from_the_tier_it_requires(
    studio_user, studio, post, tier, requires, holds, offered
):
    """Below it the notice still shows: only its button is left out."""
    tier(holds)
    post("lib:a", "Needs a look", action_label="Show", action=lambda ctx: None, requires=requires)
    panel = await open_haystack_editor(studio_user, studio)

    popup = _notices(studio_user, panel)

    assert "Needs a look" in _texts(popup)
    assert [el.text for el in _marked(popup, "graph-notice-action")] == (["Show"] if offered else [])


async def test_a_click_on_an_action_runs_it_for_this_session_and_closes_the_popup(studio_user, studio, post):
    ran_for: list[Any] = []
    post("lib:a", "Needs a look", action_label="Show", action=ran_for.append)
    panel = await open_haystack_editor(studio_user, studio)
    popup = _notices(studio_user, panel)

    (action,) = _marked(popup, "graph-notice-action")
    _click(studio_user, action)

    assert ran_for == [studio.session.context]
    assert popup.is_open is False


async def test_an_action_that_fails_says_why(studio_user, studio, post):
    """No document says what the row does then: this characterizes the current behaviour."""

    def fail(_ctx: Any) -> None:
        raise RuntimeError("the models folder is gone")

    post("lib:a", "Needs a look", action_label="Show", action=fail)
    panel = await open_haystack_editor(studio_user, studio)

    (action,) = _marked(_notices(studio_user, panel), "graph-notice-action")
    _click(studio_user, action)

    (message,) = studio_user.notify.messages
    assert "the models folder is gone" in message


async def test_only_a_dismissable_notice_has_a_dismiss_button(studio_user, studio, post):
    post("lib:a", "sticky")
    post("lib:b", "loose", dismissable=True)
    panel = await open_haystack_editor(studio_user, studio)

    popup = _notices(studio_user, panel)

    (button,) = _dismiss_buttons(popup)
    line = button.parent_slot.parent
    assert "loose" in _texts(line)
    assert "sticky" not in _texts(line)


async def test_a_dismissed_notice_is_hidden_in_that_editor_only(studio_user, studio, post):
    """The store keeps it, so another window still shows it (ADR 0069 D6)."""
    post("lib:a", "dismissed", dismissable=True)
    post("lib:b", "kept", dismissable=True)
    here, there = await open_haystack_editors(studio_user, studio, [studio.session, studio.new_session()])
    popup = _notices(studio_user, here)
    (button,) = [el for el in _dismiss_buttons(popup) if "dismissed" in _texts(el.parent_slot.parent)]

    _click(studio_user, button)

    assert _listed(studio_user, here) == {"kept"}

    # A new notice redraws both windows, so each now hides what it holds as dismissed.
    post("lib:c", "new")
    assert await eventually(lambda: "new" in _listed(studio_user, there))
    assert _listed(studio_user, there) == {"dismissed", "kept", "new"}
    assert _listed(studio_user, here) == {"kept", "new"}


# ---------------------------------------------------------------------------
# The warning on an example that would not travel
# ---------------------------------------------------------------------------

_PROBLEMS = [
    "example a.haywire refers to haywire-core:volume:project 'media'",
    "example a.haywire uses a node of haybale-other",
]


async def test_an_example_that_would_not_travel_lists_its_problems_on_a_click(studio_user, studio, entry):
    """The problems are lines of text, read in the dialog a click opens, not in a tooltip (#505).

    What puts them on the entry is the check at each save (``test_example_save_check.py``).
    """
    entry.example_problems = _PROBLEMS
    panel = await open_haystack_editor(studio_user, studio)

    (button,) = _marked(panel, "example-travel-warning")
    assert _icon(button).props["name"] == hui.icon.warning
    assert _is_warning_coloured(_icon(button))
    tips = [el for el in panel.descendants() if isinstance(el, ui.tooltip)]
    assert tips, "the row's other buttons have tooltips: the check below can see one"
    assert not [tip for tip in tips if tip.props.get("target") == f"#{button.html_id}"]
    assert not [el for el in button.descendants() if isinstance(el, ui.tooltip)]

    _click(studio_user, button, "click.stop")

    assert set(_PROBLEMS) <= _texts(_open_popup(studio_user))


async def test_a_graph_with_no_problems_shows_no_warning(studio_user, studio, entry):
    panel = await open_haystack_editor(studio_user, studio)

    assert entry.display_name in _texts(panel)
    assert _marked(panel, "example-travel-warning") == []
