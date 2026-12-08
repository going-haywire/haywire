"""Key-combo normalization and display formatting."""

from __future__ import annotations

import re

import pytest

from haywire.core.signals.keys import normalize_combo


def test_normalize_orders_modifiers_canonically():
    assert normalize_combo("Shift+Mod+a") == "Mod+Shift+A"


@pytest.mark.parametrize("bad", ["", "Mod+", "Hyper+A", "+"])
def test_normalize_rejects_malformed_combos(bad):
    with pytest.raises(ValueError, match=re.escape(repr(bad))):
        normalize_combo(bad)


@pytest.mark.parametrize(
    ("raw", "canonical"), [("f5", "F5"), ("mod+F12", "Mod+F12"), ("shift+f24", "Shift+F24")]
)
def test_normalize_accepts_function_keys(raw, canonical):
    assert normalize_combo(raw) == canonical


@pytest.mark.parametrize(
    ("raw", "canonical"),
    [("insert", "Insert"), ("mod+insert", "Mod+Insert"), ("shift+Insert", "Shift+Insert")],
)
def test_normalize_accepts_insert(raw, canonical):
    assert normalize_combo(raw) == canonical


@pytest.mark.parametrize("bad", ["Hyper", "Mod+Hyper", "F0", "F25", "Mod+Foo"])
def test_normalize_rejects_unknown_named_keys(bad):
    with pytest.raises(ValueError, match=re.escape(repr(bad))):
        normalize_combo(bad)
