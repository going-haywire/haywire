"""The account chrome: the status bar's principal and tier, and an agent chip's recency.

The status bar is read off the studio's real shell for a real session (``on_shell.py``), with a
principal signed in at a tier (the conftest's ``principal``). An agent chip's recency is
``last_seen_text``, called as the presence row calls it: an agent needs the Farmhand host connected,
and the chip only draws what the function returns.

The expected values come from ``app-shell-arch.md`` (the status bar shows "the principal and tier
when authentication is on") and ``identity_text``'s docstring ("``alice · admin``, or empty when
authentication is off"). ``last_seen_text``'s docstring asks only for "Relative recency" ("last
seen 40s ago"); its minute and hour steps come from the code alone, so those cases are a
characterization. The texts are compared by the facts they carry (a name, a tier, a count and its
unit), not by their wording.
"""

from __future__ import annotations

import re

import pytest

from haywire.core.access.tier import AccessTier
from haywire.ui.app.shell import last_seen_text
from tests.ui.shell.on_shell import status_texts


@pytest.mark.integration
@pytest.mark.anyio
async def test_the_status_bar_names_the_signed_in_principal_and_their_tier(
    studio_user, shell_page, principal
):
    principal(AccessTier.VIEW)

    await shell_page()

    assert any("alice" in text and AccessTier.VIEW.value in text for text in status_texts(studio_user))


@pytest.mark.integration
@pytest.mark.anyio
async def test_with_authentication_off_the_status_bar_names_no_principal(studio_user, shell_page):
    """With no principal the access provider answers ``admin``, and the bar does not say so."""
    await shell_page()

    assert not any(AccessTier.ADMIN.value in text for text in status_texts(studio_user))


@pytest.mark.parametrize(
    ("seconds", "count"),
    [(59, None), (60, (1, "m")), (3599, (59, "m")), (3600, (1, "h"))],
    ids=["under-a-minute", "a-minute", "under-an-hour", "an-hour"],
)
def test_an_agents_recency_counts_minutes_from_a_minute_and_hours_from_an_hour(
    seconds: float, count: tuple[int, str] | None
):
    """Under a minute it counts nothing; a text is there all the same."""
    text = last_seen_text(seconds)

    found = re.search(r"(\d+)\s*([mh])\b", text)
    assert text
    assert (None if found is None else (int(found[1]), found[2])) == count
