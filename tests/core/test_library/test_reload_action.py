"""on_reload is stored in its wire form; the enum is reachable for ordering."""

from __future__ import annotations

from typing import Any, cast

import pytest

from haywire.core.library.identity import LibraryIdentity


def _identity(**overrides):
    base = dict(
        label="Demo",
        version="0.1.0",
        folder_path="/tmp/demo",
        module_name="haybale_demo",
        name="demo",
    )
    base.update(overrides)
    return LibraryIdentity(**cast(Any, base))


def test_unknown_value_raises_at_construction():
    with pytest.raises(ValueError, match="explode"):
        _identity(on_reload="explode")
