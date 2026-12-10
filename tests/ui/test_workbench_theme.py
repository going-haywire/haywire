# tests/ui/test_workbench_theme.py
"""Tests for BaseTheme field collection and to_css_vars()."""

from __future__ import annotations

from haybale_testing.themes.workbench import TestDarkTheme, TestLightTheme
from haywire.ui.themes.decorator import theme
from haywire.ui.themes.workbench import BaseTheme, _FieldProxy

# ---------------------------------------------------------------------------
# Field collection
# ---------------------------------------------------------------------------


class TestThemeFieldCollection:
    def test_plain_string_attrs_collected(self):
        class _T(BaseTheme):
            bg_page = "#111111"
            bg_surface = "#222222"

        assert "bg_page" in _T._fields
        assert "bg_surface" in _T._fields

    def test_private_attrs_excluded(self):
        class _T(BaseTheme):
            _internal = "ignored"
            bg_page = "#111111"

        assert "_internal" not in _T._fields
        assert "bg_page" in _T._fields

    def test_fields_are_field_proxies(self):
        class _T(BaseTheme):
            bg_page = "#abcdef"

        proxy = _T._fields["bg_page"]
        assert isinstance(proxy, _FieldProxy)
        assert proxy._default == "#abcdef"

    def test_fields_fresh_per_class(self):
        class _A(BaseTheme):
            a_color = "#aaaaaa"

        class _B(BaseTheme):
            b_color = "#bbbbbb"

        assert "b_color" not in _A._fields
        assert "a_color" not in _B._fields

    def test_base_class_has_empty_fields(self):
        assert BaseTheme._fields == {}


# ---------------------------------------------------------------------------
# to_css_vars()
# ---------------------------------------------------------------------------


class TestToCssVars:
    def test_returns_dict_with_hw_prefix(self):
        t = TestDarkTheme()
        css = t.to_css_vars()
        for key in css:
            assert key.startswith("--hw-"), f"CSS var {key!r} should start with '--hw-'"

    def test_dark_bg_page(self):
        t = TestDarkTheme()
        css = t.to_css_vars()
        assert css["--hw-bg-page"] == "#111111"

    def test_light_bg_page(self):
        t = TestLightTheme()
        css = t.to_css_vars()
        assert css["--hw-bg-page"] == "#ffffff"

    def test_custom_theme_values(self):
        @theme(theme_type="workbench", registry_id="_test_css_vars")
        class _T(BaseTheme):
            bg_page = "#aabbcc"
            accent = "#112233"

        t = _T()
        css = t.to_css_vars()
        assert css.get("--hw-bg-page") == "#aabbcc"
        assert css.get("--hw-accent") == "#112233"

    def test_dark_theme_has_all_major_tokens(self):
        t = TestDarkTheme()
        css = t.to_css_vars()
        for token in (
            "--hw-bg-page",
            "--hw-accent",
            "--hw-text-body",
            "--hw-node-bg",
            "--hw-canvas-bg",
            "--hw-topbar-bg",
            "--hw-statusbar-bg",
            "--hw-console-bg",
        ):
            assert token in css, f"Missing token: {token}"

    def test_missing_field_not_in_result(self):
        """A field listed in _CSS_TOKEN_MAP but missing from _fields is silently skipped."""

        class _Sparse(BaseTheme):
            bg_page = "#ffffff"
            # nothing else

        t = _Sparse()
        css = t.to_css_vars()
        assert "--hw-bg-page" in css
        assert "--hw-accent" not in css  # not defined in _Sparse

    def test_a_subclass_emits_its_parent_themes_tokens_with_the_nearest_value(self):
        """#384: a theme derived from another lost every token its parents set."""

        class _Base(BaseTheme):
            bg_page = "#111111"
            accent = "#222222"

        class _Variant(_Base):
            accent = "#333333"

        class _Derived(_Variant):
            text_body = "#444444"

        css = _Derived().to_css_vars()
        assert css == {
            "--hw-bg-page": "#111111",
            "--hw-accent": "#333333",
            "--hw-text-body": "#444444",
        }

    def test_edge_extra_lengths_emitted_only_when_set(self):
        """The selected/active edge extras are optional: unset, canvas.vue's 1px/2px fallbacks apply."""

        class _WithExtras(BaseTheme):
            edge_selected_extra = "3px"
            edge_active_extra = "5px"

        class _WithoutExtras(BaseTheme):
            edge_active = "#ff8800"

        css = _WithExtras().to_css_vars()
        assert css["--hw-edge-selected-extra"] == "3px"
        assert css["--hw-edge-active-extra"] == "5px"

        css = _WithoutExtras().to_css_vars()
        assert "--hw-edge-selected-extra" not in css
        assert "--hw-edge-active-extra" not in css

    def test_edge_glow_tokens_emitted_only_when_set(self):
        """The selected-edge glow is optional: unset, canvas.vue's 12px / 60% fallbacks apply."""

        class _WithGlow(BaseTheme):
            edge_glow_size = "20px"
            edge_glow_strength = "80%"

        class _WithoutGlow(BaseTheme):
            edge_selected = "#ff8800"

        css = _WithGlow().to_css_vars()
        assert css["--hw-edge-glow-size"] == "20px"
        assert css["--hw-edge-glow-strength"] == "80%"

        css = _WithoutGlow().to_css_vars()
        assert "--hw-edge-glow-size" not in css
        assert "--hw-edge-glow-strength" not in css


# ---------------------------------------------------------------------------
# @theme(theme_type='workbench') decorator
# ---------------------------------------------------------------------------


class TestWorkbenchThemeDecorator:
    def test_class_identity_set(self):
        assert TestDarkTheme.class_identity.registry_id == "TestDarkTheme"
        assert TestDarkTheme.class_identity.theme_type == "workbench"

    def test_registry_key_format(self):
        """Standard 3-segment reg_key — theme_type lives on class_identity,
        not encoded into the key (unlike the pre-collapse 4-segment format).
        """
        assert TestDarkTheme.class_identity.registry_key == "haybale-testing:theme:TestDarkTheme"
