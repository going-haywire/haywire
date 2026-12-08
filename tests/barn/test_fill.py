"""FILL — the example library's structured background type.

``to_css`` is the whole contract: it is the only thing that turns a FILL into
CSS, and it must be *total*. A graph file is editable by hand, so every
reachable field combination has to yield a valid ``background`` value rather
than raising or emitting something that breaks the card's render.
"""

from __future__ import annotations

import json

import pytest

from haybale_example.types.fill import FILL, LINEAR


class TestHostileValues:
    """A graph file is hand-editable, so to_css must never raise or leak."""

    def test_a_semicolon_in_a_colour_cannot_inject_css(self):
        """The reason FILL exists rather than a free-text CSS string: NiceGUI's
        .style() splits on ';', so a value carrying one would escape its own
        declaration and add arbitrary rules to the card.
        """
        fill = FILL(stops=[{"color": "red; position: fixed; top: 0; width: 100vw", "at": 0}])
        assert ";" not in fill.to_css()
        assert fill.to_css() == "#1e1e1eff"

    @pytest.mark.parametrize("hostile", ["a{}b", "url(x)/*c*/", "\\65 vil"])
    def test_css_punctuation_is_rejected_wholesale(self, hostile):
        assert FILL(stops=[{"color": hostile, "at": 0}]).to_css() == "#1e1e1eff"

    @pytest.mark.parametrize(("given", "expected"), [(-50, 0), (0, 0), (100, 100), (900, 100)])
    def test_stop_positions_are_clamped(self, given, expected):
        fill = FILL(kind=LINEAR, stops=[{"color": "#111", "at": given}, {"color": "#222", "at": 50}])
        assert f"{expected}%" in fill.to_css()

    def test_a_non_numeric_angle_falls_back(self):
        fill = FILL(kind=LINEAR, stops=[{"color": "#1", "at": 0}, {"color": "#2", "at": 100}])
        fill.angle = "sideways"  # type: ignore[assignment]  # the point: JSON can hold anything
        assert fill.to_css().startswith("linear-gradient(135deg,")

    def test_a_malformed_stop_does_not_raise(self):
        """Non-dict stops are dropped at construction — a hand-edited graph must
        not blow up before to_css ever gets a chance to clean it.
        """
        fill = FILL(kind=LINEAR, stops=["not-a-dict", None])
        assert fill.stops == [{"color": "#1e1e1eff", "at": 0}]
        assert fill.to_css().startswith("linear-gradient(")


class TestSerialization:
    def test_roundtrips_through_json(self):
        fill = FILL(
            kind=LINEAR, angle=90, stops=[{"color": "#667eea", "at": 0}, {"color": "#764ba2", "at": 100}]
        )
        restored = FILL.from_dict(json.loads(json.dumps(fill.to_dict())))
        assert restored == fill
        assert restored.to_css() == fill.to_css()

    def test_from_dict_tolerates_garbage(self):
        for junk in [{}, {"kind": "nonsense"}, {"stops": "not-a-list"}, {"angle": "x"}]:
            assert isinstance(FILL.from_dict(junk), FILL)
