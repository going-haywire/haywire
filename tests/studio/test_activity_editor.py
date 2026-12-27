"""The Agent Activity editor: what agent principals have been doing, read from the activity tracker.

The studio's real shell is drawn for a real session (``real_shell.py``), and the editor is opened in
its slot as the account menu's entry opens it (that entry: ``tests/ui/menus/test_account_menu.py``).
The tracker is the process's own; each test records the calls it needs on it, as the Farmhand
server records an agent's tool call, and clears it before and after. An agent's call reaches an
open page as ``FarmhandActivity``, which the studio's app broadcasts when the tracker changes; the
test publishes it on the session in the app's place, since this file builds no ``HaywireApp``.

The expected values come from:

- the editor's docstrings: it reads the tracker on every draw and redraws on ``FarmhandActivity``,
  "so a call that starts while the tab is open appears without the human doing anything"; Clear
  wipes finished calls only and never touches one in flight; each row's detail button opens a
  popup with the call's arguments and result, and a payload the tracker truncated mid-token still
  shows, as its text (``_safe_loads``);
- ``ActivityTracker``: ``arguments`` and ``result`` are JSON text, truncated past
  ``PAYLOAD_CHAR_CAP``;
- ``ActivitySettingsPanel``: the app settings' Activity section renders ``ActivitySettings``, the
  history size and the audit log path.

``format_duration`` and ``format_age`` have no stated rule beyond their docstrings ("sub-second
calls are the common case", "relative like the presence chip's own text"): their tests are
characterizations of each branch's boundary.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui

from haybale_studio.editors.activity_editor import ActivityEditor, format_age, format_duration
from haywire.core.access import AccessTier
from haywire.core.di.context import get_activity_tracker
from haywire.core.farmhand.activity import PAYLOAD_CHAR_CAP
from haywire.core.farmhand.settings import ActivitySettings
from haywire.core.signals import FarmhandActivity, Reveal
from haywire.ui import elements as hui
from haywire.ui.components.popup import Popup
from tests.studio.real_shell import binding, shown_in, shown_panel
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click, send, type_text

_INFO = ActivityEditor.class_identity.default_slot


@pytest.fixture
def tracker() -> Iterator[Any]:
    """The process's activity tracker, empty; emptied again after the test."""
    shared = get_activity_tracker()
    shared.clear()
    yield shared
    shared.clear()


async def _open_editor(user: Any, studio: Any, open_shell: Any) -> ui.element:
    """Open the shell, then the editor in its slot; return the tab panel it draws in."""
    await open_shell()
    with user:
        studio.session.publish(Reveal(editor=ActivityEditor))
    assert shown_in(user, _INFO) == binding(ActivityEditor)
    panel = shown_panel(user, _INFO)
    assert panel is not None
    return panel


def _tools_shown(panel: ui.element, tools: set[str]) -> set[str]:
    """Which of ``tools`` (names the test gave its calls) the editor shows a row for."""
    return {str(el.text) for el in panel.descendants() if isinstance(el, ui.label)} & tools


def _row_of(panel: ui.element, tool: str) -> ui.element:
    """The row of the call named ``tool``: the row that holds its label."""
    (label,) = [el for el in panel.descendants() if isinstance(el, ui.label) and el.text == tool]
    row = label.parent_slot.parent if label.parent_slot is not None else None
    assert row is not None
    return row


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_call_started_while_the_editor_is_open_shows_when_the_activity_signal_arrives(
    studio_user, studio, open_shell, tracker, tier
):
    tier(AccessTier.VIEW)
    panel = await _open_editor(studio_user, studio, open_shell)
    tracker.start("agent", "probe_tool")
    assert _tools_shown(panel, {"probe_tool"}) == set(), "nothing redraws the editor until the signal"

    with studio_user:
        studio.session.publish(FarmhandActivity())

    assert await eventually(lambda: _tools_shown(shown_panel(studio_user, _INFO), {"probe_tool"}) != set())


@pytest.mark.integration
@pytest.mark.anyio
async def test_clear_drops_the_finished_calls_and_keeps_the_running_one(
    studio_user, studio, open_shell, tracker, tier
):
    tier(AccessTier.VIEW)
    tracker.start("agent", "still_going")
    tracker.finish(tracker.start("agent", "done_one"))
    panel = await _open_editor(studio_user, studio, open_shell)
    assert _tools_shown(panel, {"still_going", "done_one"}) == {"still_going", "done_one"}

    (clear,) = [
        el
        for el in panel.descendants()
        if isinstance(el, ui.button) and el.props.get("icon") == hui.icon.clear
    ]
    click(studio_user, clear)

    assert _tools_shown(shown_panel(studio_user, _INFO), {"still_going", "done_one"}) == {"still_going"}
    assert [record.tool for record in tracker.running_calls()] == ["still_going"]


def _detail(user: Any, panel: ui.element, tool: str) -> list[Any]:
    """Click the detail button of the call ``tool``; return what the popup's two viewers hold, in order."""
    before = {el.id for el in user.client.elements.values() if isinstance(el, Popup)}
    (button,) = [
        el
        for el in _row_of(panel, tool).descendants()
        if isinstance(el, ui.icon) and el.props.get("name") == "data_object"
    ]
    send(user, button, "click")
    (popup,) = [el for el in user.client.elements.values() if isinstance(el, Popup) and el.id not in before]
    assert popup.is_open
    viewers = [el for el in popup.descendants() if isinstance(el, ui.json_editor)]
    return [viewer.properties["content"]["json"] for viewer in viewers]


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_calls_detail_shows_its_arguments_then_its_result(
    studio_user, studio, open_shell, tracker, tier
):
    tier(AccessTier.VIEW)
    tracker.finish(tracker.start("agent", "shaped", {"size": 3}), result={"made": [1, 2]})
    panel = await _open_editor(studio_user, studio, open_shell)

    assert _detail(studio_user, panel, "shaped") == [{"size": 3}, {"made": [1, 2]}]


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_payload_cut_mid_token_shows_as_its_text(studio_user, studio, open_shell, tracker, tier):
    """The tracker truncates past its cap, which can leave JSON no parser takes; the popup still shows it."""
    tier(AccessTier.VIEW)
    tracker.finish(tracker.start("agent", "huge", {"blob": "x" * (PAYLOAD_CHAR_CAP * 2)}))
    (record,) = tracker.recent()
    with pytest.raises(json.JSONDecodeError):
        json.loads(record.arguments)
    panel = await _open_editor(studio_user, studio, open_shell)

    (arguments, _result) = _detail(studio_user, panel, "huge")

    assert arguments == record.arguments


@pytest.mark.integration
@pytest.mark.anyio
async def test_the_activity_section_of_the_app_settings_draws_a_row_for_each_activity_setting(
    studio_user, open_shell, tier
):
    """The section is drawn with the Activity settings, history size and log path, and no other schema."""
    from haybale_studio.panels.properties.setting.app import ActivitySettingsPanel

    tier(AccessTier.EDIT)  # the app settings are edited from edit up
    await open_shell()
    key = ActivitySettingsPanel.class_identity.registry_key

    (section,) = [
        el for el in studio_user.client.elements.values() if el.props.get("data-testid") == f"panel:{key}"
    ]

    assert [el.props["data-field"] for el in section.descendants() if el.props.get("data-field")] == [
        "history_size",
        "log_path",
    ]


@pytest.mark.integration
@pytest.mark.anyio
async def test_a_log_path_typed_in_the_activity_section_is_the_one_the_tracker_reads(
    studio_user, studio, open_shell, tier
):
    from haybale_studio.panels.properties.setting.app import ActivitySettingsPanel

    tier(AccessTier.EDIT)
    await open_shell()
    key = ActivitySettingsPanel.class_identity.registry_key
    (section,) = [
        el for el in studio_user.client.elements.values() if el.props.get("data-testid") == f"panel:{key}"
    ]
    (row,) = [el for el in section.descendants() if el.props.get("data-field") == "log_path"]
    (field,) = [el for el in row.descendants() if isinstance(el, ui.input)]
    settings = studio.library_service.get_settings_registry()
    try:
        type_text(studio_user, field, "logs/agents.jsonl")
        send(studio_user, field, "blur")

        assert ActivitySettings().log_path == "logs/agents.jsonl"
    finally:
        settings.reset_global("farmhand.activity.log_path")


@pytest.mark.unit
@pytest.mark.parametrize(
    ("seconds", "shown"),
    [(0.0, "0ms"), (0.999, "999ms"), (1.0, "1.0s"), (59.94, "59.9s"), (60.0, "1m 0s"), (90.0, "1m 30s")],
)
def test_a_duration_is_shown_in_milliseconds_seconds_or_minutes(seconds, shown):
    """A characterization: each unit's lower end, and the last value before the next."""
    assert format_duration(seconds) == shown


@pytest.mark.unit
@pytest.mark.parametrize(
    ("seconds", "shown"),
    [
        (0.999, "just now"),
        (1.0, "1s ago"),
        (59.9, "59s ago"),
        (60.0, "1m ago"),
        (3599.0, "59m ago"),
        (3600.0, "1h ago"),
    ],
)
def test_an_age_is_shown_as_just_now_or_in_seconds_minutes_or_hours(seconds, shown):
    """A characterization: each unit's lower end, and the last value before the next."""
    assert format_age(seconds) == shown
