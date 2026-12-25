"""A slot shows a principal only the editors their tier reaches, as ``requires=`` declares (ADR 0027).

The studio's real shell is drawn for a real session (``on_slot.py``) whose principal holds the
tier the folder's ``tier`` fixture sets: the access provider's answer, the one part of the access
check outside the process (the roster, a file under ``~/.haywire``). The editors are a library of
the test's own on the CONTEXT rail: one a viewer may open, one for admins only, and one of each
that opens on demand in the EDIT slot.

The expected values come from:

- ``docs/architecture/studio/app-shell/app-shell-arch.md``: "an editor above the principal's tier
  is neither in a bar nor drawn";
- the docstrings of ``Slot``: ``add_binding`` refuses an editor above the tier, so "a refused
  binding never enters ``_bindings``, so ``to_snapshot`` cannot persist it into the project's
  ``workspace_state.json``, which every principal shares"; ``_editor_accessible`` reads the tier
  "live on every call, so a demotion takes effect on the next redraw".

Which shipped editor needs which tier is classified in
``tests/studio/test_component_access_classification.py``.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest

from haywire.core.access import AccessTier
from haywire.core.signals import Reveal
from haywire.ui.editor.identity import SlotName
from tests.ui.slots.on_slot import (
    EDITOR_PRELUDE,
    EditorLibrary,
    binding,
    click_tab,
    editor_library_in,
    save_layout,
    saved_layout,
    shown_in,
    slot_element,
    tabs_in,
    write_layout,
)

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

CONTEXT, EDIT = SlotName.CONTEXT, SlotName.EDIT

_TIERED = (
    EDITOR_PRELUDE
    + """
@editor(default_slot=SlotName.CONTEXT, label="Facts", order=900, requires=AccessTier.VIEW)
class Facts(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("facts")


@editor(default_slot=SlotName.CONTEXT, label="Keys", order=901, requires=AccessTier.ADMIN)
class Keys(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("keys")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Reader", requires=AccessTier.VIEW)
class Reader(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("reader")


@editor(default_slot=SlotName.EDIT, opens=OpenBehavior.ON_CONTEXT, label="Vault", requires=AccessTier.ADMIN)
class Vault(BaseEditor):
    def draw(self, context, container):
        with container:
            mark("vault")
"""
)


@pytest.fixture(scope="module")
def editors(library_system: Any, tmp_path_factory: pytest.TempPathFactory) -> Iterator[EditorLibrary]:
    """The file's editors, in the session's editor registry for the file's tests."""
    with editor_library_in(
        library_system, tmp_path_factory.mktemp("access"), {"tiered": _TIERED}
    ) as library:
        yield library


@pytest.fixture
def principal(studio: Any, tier: Any) -> Any:
    """Sign ``alice`` in on the session, as the page handler does from her cookie: ``principal(tier)``."""

    def sign_in(held: AccessTier) -> None:
        tier(held)
        studio.session.context.principal = "alice"

    return sign_in


def _drawn_bindings(user: Any, slot: SlotName) -> set[str]:
    """The bindings ``slot`` holds a panel for: the editors it can draw."""
    return {
        str(el.props["data-hw-binding"])
        for el in slot_element(user, slot).descendants()
        if "data-hw-binding" in el.props
    }


@pytest.mark.parametrize(("held", "offered"), [(AccessTier.VIEW, False), (AccessTier.ADMIN, True)])
async def test_an_editor_above_the_principals_tier_is_neither_in_the_rail_nor_drawn(
    studio_user, open_shell, editors, principal, held: AccessTier, offered: bool
):
    facts, keys = binding(editors.editor("tiered", "Facts")), binding(editors.editor("tiered", "Keys"))
    principal(held)

    await open_shell()

    assert facts in tabs_in(studio_user, CONTEXT)
    assert (keys in tabs_in(studio_user, CONTEXT)) is offered
    assert (keys in _drawn_bindings(studio_user, CONTEXT)) is offered


@pytest.mark.parametrize(("held", "opened"), [(AccessTier.VIEW, False), (AccessTier.ADMIN, True)])
async def test_a_reveal_of_an_editor_above_the_principals_tier_opens_nothing(
    studio_user, studio, open_shell, editors, principal, held: AccessTier, opened: bool
):
    reader, vault = editors.editor("tiered", "Reader"), editors.editor("tiered", "Vault")
    principal(held)
    await open_shell()
    with studio_user:
        studio.session.publish(Reveal(editor=reader))

    with studio_user:
        studio.session.publish(Reveal(editor=vault))

    assert (binding(vault) in tabs_in(studio_user, EDIT)) is opened
    assert shown_in(studio_user, EDIT) == binding(vault if opened else reader)


async def test_a_layout_saved_by_a_principal_keeps_no_editor_above_their_tier(
    studio_user, studio, open_shell, editors, principal, tmp_path
):
    """The layout is the project's, shared by every principal; saving it needs edit (the top bar's Save)."""
    reader, vault = editors.editor("tiered", "Reader"), editors.editor("tiered", "Vault")
    principal(AccessTier.EDIT)
    shell = await open_shell()
    for editor in (reader, vault):
        with studio_user:
            studio.session.publish(Reveal(editor=editor))

    save_layout(studio, shell)

    keys = [entry["key"] for entry in saved_layout(tmp_path)["edit"]["editors"]]
    assert keys == [reader.class_identity.registry_key]


async def test_a_saved_layout_opens_no_tab_above_the_principals_tier(
    studio_user, open_page, editors, principal, tmp_path
):
    reader, vault = editors.editor("tiered", "Reader"), editors.editor("tiered", "Vault")
    write_layout(
        tmp_path,
        {
            "edit": {
                "active_key": binding(vault),
                "editors": [
                    {"key": binding(vault), "label": "Vault"},
                    {"key": binding(reader), "label": "Reader"},
                ],
            }
        },
    )
    principal(AccessTier.VIEW)

    await open_page()

    assert tabs_in(studio_user, EDIT) == [binding(reader)]
    assert shown_in(studio_user, EDIT) == binding(reader)


async def test_a_demoted_principals_rail_shows_less_from_its_next_redraw(
    studio_user, open_shell, editors, tier, principal
):
    """The tier is read live: no re-login, no eviction; the rail's next draw leaves the editor out."""
    facts, keys = binding(editors.editor("tiered", "Facts")), binding(editors.editor("tiered", "Keys"))
    principal(AccessTier.ADMIN)
    await open_shell()
    assert keys in tabs_in(studio_user, CONTEXT)

    tier(AccessTier.VIEW)
    click_tab(studio_user, CONTEXT, facts)

    assert facts in tabs_in(studio_user, CONTEXT)
    assert keys not in tabs_in(studio_user, CONTEXT)
