"""``hui.count_badge`` — a count on a status colour, readable in every theme.

Both colours come from tokens: the fill is the status token, the text the page
background, so the pair stays legible however a theme sets them.
"""

from __future__ import annotations

from collections.abc import AsyncGenerator

import pytest
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haywire.ui import elements as hui


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


@pytest.mark.unit
def test_an_unknown_tone_is_refused() -> None:
    with pytest.raises(ValueError, match="tone"):
        hui.count_badge(1, tone="purple")
