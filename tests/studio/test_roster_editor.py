"""The Accounts editor (``RosterEditor``) re-tiers principals, but never the admin using it.

A logged-in admin cannot change their own tier from the roster UI. No page states this rule; it is
the editor's own (the row's lock and the guard in ``_set_tier``), so the test of it characterizes
the editor (CS-V10). The editor writes through the same operations as the CLI, into the security
document, ``~/.haywire/security.json``, here under a home in ``tmp_path``.

Who may open the editor, and the account menu's panels, are in the tables of
``test_component_access_classification.py``.

The studio's real shell (``real_shell.py``) holds the editor; a tier is picked as the browser
reports a pick in a row's select.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing.user_interaction import UserInteraction

from haybale_studio.editors.roster_editor import RosterEditor
from haywire.core.access import AccessTier
from haywire.core.signals import Reveal
from haywire_studio.auth.operations import add_user, enable_auth
from haywire_studio.security.document import load_document
from tests.studio.real_shell import binding, shown_in, shown_panel

STRONG = "Correct-Horse9"


@pytest.fixture
def document(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A roster with two admins, ``alice`` and ``carol``, and ``bob`` at edit; authentication on."""
    home = tmp_path / "home"
    (home / ".haywire").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: home)
    path = home / ".haywire" / "security.json"
    add_user("alice", STRONG, AccessTier.ADMIN, path=path)
    add_user("carol", STRONG, AccessTier.ADMIN, path=path)
    add_user("bob", STRONG, AccessTier.EDIT, path=path)
    enable_auth("alice", STRONG, path=path)
    return path


def _tier_of(name: str) -> AccessTier:
    (principal,) = [p for p in load_document().auth.principals if p.name == name]
    return principal.tier


def _tier_select(user: Any, name: str) -> ui.select:
    """The select of ``name``'s row in the roster."""
    panel = shown_panel(user, RosterEditor.class_identity.default_slot)
    assert panel is not None
    (select,) = [
        el
        for row in panel.descendants()
        if isinstance(row, ui.row)
        and any(isinstance(c, ui.label) and c.text == name for c in row.default_slot.children)
        for el in row.default_slot.children
        if isinstance(el, ui.select)
    ]
    return select


def _pick(user: Any, select: ui.select, value: str) -> None:
    """Pick ``value`` in ``select``, as the browser reports it: the option's index and label."""
    index = list(select.options).index(value)
    UserInteraction(user, {select}, None).trigger("update:modelValue", {"value": index, "label": value})


async def _open_roster_as(user: Any, studio: Any, open_shell: Any, tier: Any, name: str) -> None:
    tier(AccessTier.ADMIN)
    studio.session.context.principal = name
    await open_shell()
    with user:
        studio.session.publish(Reveal(editor=RosterEditor))
    assert shown_in(user, RosterEditor.class_identity.default_slot) == binding(RosterEditor)


@pytest.mark.integration
@pytest.mark.anyio
async def test_an_admin_re_tiers_another_principal(studio_user, studio, open_shell, tier, document) -> None:
    await _open_roster_as(studio_user, studio, open_shell, tier, "alice")

    _pick(studio_user, _tier_select(studio_user, "bob"), "view")

    assert _tier_of("bob") is AccessTier.VIEW


@pytest.mark.integration
@pytest.mark.anyio
async def test_an_admin_cannot_change_their_own_tier(
    studio_user, studio, open_shell, tier, document
) -> None:
    """Their row's select is locked, and a pick sent to it anyway changes nothing."""
    await _open_roster_as(studio_user, studio, open_shell, tier, "alice")
    own = _tier_select(studio_user, "alice")

    _pick(studio_user, own, "view")

    assert "disable" in own.props
    assert _tier_of("alice") is AccessTier.ADMIN


@pytest.mark.parametrize(("principal", "offered"), [(None, False), ("alice", True)])
def test_log_out_is_offered_only_to_a_logged_in_principal(
    studio, principal: str | None, offered: bool
) -> None:
    """With authentication off there is no principal, and nothing to log out of."""
    from haybale_studio.panels.account.account import LogoutPanel

    studio.session.context.principal = principal

    assert LogoutPanel.poll(studio.session.context) is offered


def test_account_panels_target_the_account_menu() -> None:
    from haybale_studio.panels.account.account import LogoutPanel, OpenRosterPanel
    from haywire.barn.builtin.surfaces import AccountMenuSurface

    assert LogoutPanel.class_identity.surface is AccountMenuSurface
    assert OpenRosterPanel.class_identity.surface is AccountMenuSurface
