"""The workbench themes the barn ships keep the theme canon's rule: each sets every token.

The expected values come from:

- the theme canon's *Rules*: "a workbench theme sets every token", since one it leaves out shows,
  after a switch, the value of the theme the page was loaded with, and has none at startup;
- the design guide, section 2: every token but the ones marked optional, whose list is
  ``BaseTheme.optional_tokens``, among all of ``BaseTheme.tokens``.

The themes are the ones the session's library system registers from the barn, as the studio
registers them (#744: the testing library's two workbench themes left out six tokens).
"""

from __future__ import annotations

import pytest

from haywire.ui.themes.workbench import BaseTheme

# A theme of each library that ships workbench themes: the registry must hold them for the check
# below to check anything (CS-V9).
_KNOWN = (
    "haybale-studio:theme:HaywireDarkTheme",
    "haybale-testing:theme:TestDarkTheme",
    "haybale-testing:theme:TestLightTheme",
)


@pytest.mark.integration
def test_every_shipped_workbench_theme_sets_every_token_but_the_optional_ones(library_system):
    registry = library_system.get_theme_registry()
    keys = registry.list_workbench_keys()
    required = BaseTheme.tokens - BaseTheme.optional_tokens

    assert set(_KNOWN) <= set(keys)
    left_out = {key: sorted(required - set(registry.get_workbench(key).to_css_vars())) for key in keys}
    assert {key: tokens for key, tokens in left_out.items() if tokens} == {}


@pytest.mark.unit
def test_each_optional_token_is_a_token():
    """A misspelt name in ``optional_tokens`` would let a theme leave out the real token unnoticed."""
    assert BaseTheme.optional_tokens <= BaseTheme.tokens
