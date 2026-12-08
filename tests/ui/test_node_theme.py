# tests/ui/test_node_theme.py
"""Tests for BaseTheme field collection and to_css_vars(), from the node-authoring side.

BaseTheme is one class for both flavours (see test_workbench_theme.py for the
workbench-authoring side of the same mechanics) — these tests exercise
@theme(theme_type='node') specifically: what a node-scoped theme is allowed
to declare and how its declarations resolve through to_css_vars().
"""

from __future__ import annotations

from haybale_testing.themes.node import TestNodeTheme

# ---------------------------------------------------------------------------
# Field collection
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# to_css_vars() — the only way to read a theme
# ---------------------------------------------------------------------------


class TestToCssVars:
    def test_emits_mapped_tokens(self):
        v = TestNodeTheme().to_css_vars()
        assert v["--hw-node-bg"] == "#123456"
        assert v["--hw-node-border-color"] == "#234567"


# ---------------------------------------------------------------------------
# @theme(theme_type='node') decorator
# ---------------------------------------------------------------------------
