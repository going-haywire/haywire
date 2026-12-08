"""Unit tests for the element-side CodeMirror translation helpers."""

from __future__ import annotations

from haywire.ui.extends.codemirror.code_intelligence import (
    _render_doc_html,
)


def test_render_doc_html_does_not_italicize_underscored_identifiers():
    # code-friendly extra: as_inlet must NOT become as<em>inlet
    html = _render_doc_html(None, "Uses FLOAT.as_inlet() here.")
    assert "as_inlet" in html
    assert "as<em>inlet" not in html
