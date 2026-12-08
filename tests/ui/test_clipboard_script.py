"""The clipboard script must work outside a secure context (LAN studio over http)."""

from __future__ import annotations

import json

import pytest

from haywire.ui.elements.elements import clipboard_script


@pytest.mark.parametrize(
    "value",
    [
        "plain",
        "with 'single' quotes",
        'with "double" quotes',
        "with\nnewline",
        "with </script> tag",
        "with \\ backslash",
        "with `backtick` and ${template}",
        "",
    ],
)
def test_value_is_json_encoded_not_interpolated(value):
    """A token or a path could contain anything — never build JS by concatenation."""
    script = clipboard_script(value)
    assert json.dumps(value) in script


def test_a_quote_in_the_value_cannot_break_out_of_the_string():
    script = clipboard_script('"; alert(1); //')
    assert "alert(1)" not in script.replace(json.dumps('"; alert(1); //'), "")
