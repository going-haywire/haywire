"""The canvas's generated JavaScript matches its Python source (scripts/generate_vue_events.py)."""

from __future__ import annotations

from pathlib import Path

import pytest

from haywire.ui.components.graph import generators

pytestmark = pytest.mark.unit

_GENERATED = Path(generators.__file__).parent / "generated"


@pytest.mark.parametrize("name", sorted(generators.GENERATED_FILES))
def test_a_generated_file_is_up_to_date(name: str) -> None:
    expected = generators.GENERATED_FILES[name]()
    assert (_GENERATED / name).read_text() == expected, (
        f"generated/{name} is stale: run `uv run python scripts/generate_vue_events.py`"
    )
