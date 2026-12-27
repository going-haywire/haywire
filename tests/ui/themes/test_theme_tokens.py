"""What a theme gives the studio's CSS: ``BaseTheme.to_css_vars()``, the one way to read a theme.

A workbench and a node theme are one class (ADR 0031, 3), so one file covers both. The expected
values come from:

- ``BaseTheme``'s docstring: a token is a class attribute holding a string, named after the
  token without its prefix (``node_bg`` sets ``--hw-node-bg``); a subclass inherits its parents'
  values and overrides the ones it sets (#384); a name that is not a token is ignored, without
  an error;
- the theme canon's *Rules*: the same, and "a misspelt token is silent";
- ADR 0031, 1: a node theme may set any token of the vocabulary, ``node_selected``,
  ``node_active`` and ``node_shadow`` among them;
- the design guide, section 2: the tokens' CSS names, the optional edge tokens among them
  (``--hw-edge-glow-size``, ``--hw-edge-selected-extra`` and the rest).

Each theme is the test's own, declared with ``@theme`` as the canon shows. No page: what a theme
emits is a plain call, and how a page applies it is ``tests/studio/test_theme_reload.py``'s.
"""

from __future__ import annotations

import pytest

from haywire.ui.themes.decorator import theme
from haywire.ui.themes.workbench import BaseTheme

pytestmark = pytest.mark.unit


def test_a_theme_emits_each_token_it_sets_under_its_css_name_with_its_value():
    """A value goes to CSS as written: a gradient, and a length with its unit."""

    @theme(theme_type="workbench", label="Set")
    class Set(BaseTheme):
        bg_page = "#111111"
        accent = "#222222"
        node_bg = "linear-gradient(135deg, #667eea 0%, #764ba2 100%)"
        node_border_width = "3px"
        edge_selected_extra = "3px"
        edge_active_extra = "5px"
        edge_glow_size = "20px"
        edge_glow_strength = "80%"

    assert Set().to_css_vars() == {
        "--hw-bg-page": "#111111",
        "--hw-accent": "#222222",
        "--hw-node-bg": "linear-gradient(135deg, #667eea 0%, #764ba2 100%)",
        "--hw-node-border-width": "3px",
        "--hw-edge-selected-extra": "3px",
        "--hw-edge-active-extra": "5px",
        "--hw-edge-glow-size": "20px",
        "--hw-edge-glow-strength": "80%",
    }


def test_a_name_that_is_no_token_emits_nothing_and_raises_nothing():
    @theme(theme_type="node", label="Typo")
    class Typo(BaseTheme):
        node_bg = "#123456"
        node_bgg = "#ff0000"  # a misspelt node_bg

    assert Typo().to_css_vars() == {"--hw-node-bg": "#123456"}


def test_a_subclass_emits_its_parent_themes_tokens_with_the_nearest_value():
    """#384: a theme derived from another lost every token its parents set."""

    class Base(BaseTheme):
        bg_page = "#111111"
        accent = "#222222"

    class Variant(Base):
        accent = "#333333"

    @theme(theme_type="workbench", label="Derived")
    class Derived(Variant):
        text_body = "#444444"

    assert Derived().to_css_vars() == {
        "--hw-bg-page": "#111111",
        "--hw-accent": "#333333",
        "--hw-text-body": "#444444",
    }


def test_two_themes_of_one_base_emit_only_their_own_tokens():
    @theme(theme_type="workbench", label="A")
    class A(BaseTheme):
        bg_page = "#aaaaaa"

    @theme(theme_type="workbench", label="B")
    class B(BaseTheme):
        accent = "#bbbbbb"

    assert (A().to_css_vars(), B().to_css_vars()) == (
        {"--hw-bg-page": "#aaaaaa"},
        {"--hw-accent": "#bbbbbb"},
    )


def test_a_node_theme_may_set_any_token_of_the_vocabulary():
    """ADR 0031, 1: no node-scoped subset.

    Selection, active and shadow are emitted too, though a single node's theme writes them below
    the element that reads them (theme canon, *Rules*).
    """

    @theme(theme_type="node", label="Wide")
    class Wide(BaseTheme):
        text_body = "rgba(255,255,255,0.9)"
        bg_input = "#0a0a12"
        accent = "#ff00aa"
        node_selected = "#00aaff"
        node_active = "#aaff00"
        node_shadow = "rgba(0,0,0,0.4)"

    assert Wide().to_css_vars() == {
        "--hw-text-body": "rgba(255,255,255,0.9)",
        "--hw-bg-input": "#0a0a12",
        "--hw-accent": "#ff00aa",
        "--hw-node-selected": "#00aaff",
        "--hw-node-active": "#aaff00",
        "--hw-node-shadow": "rgba(0,0,0,0.4)",
    }
