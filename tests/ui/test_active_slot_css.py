"""The active slot lights its bars: one rule group per slot, keyed by ``<html data-hw-active-slot>``."""

from __future__ import annotations

import pytest

from haywire.ui.themes.workbench import BaseTheme

pytestmark = pytest.mark.unit


def _workbench_themes() -> list[type[BaseTheme]]:
    from haybale_studio.themes.workbench import HaywireDarkTheme, HaywireLightTheme
    from haybale_testing.themes.workbench import TestDarkTheme, TestLightTheme

    return [HaywireDarkTheme, HaywireLightTheme, TestDarkTheme, TestLightTheme]


@pytest.mark.parametrize("theme_cls", _workbench_themes(), ids=lambda cls: cls.__name__)
def test_every_workbench_theme_sets_the_active_colour(theme_cls: type[BaseTheme]) -> None:
    """A theme switch never removes a token, so one theme's value would stick in a theme without one."""
    css_vars = theme_cls().to_css_vars()

    active = css_vars.get("--hw-slot-bar-bg-active")

    assert active is not None
    assert active not in (css_vars["--hw-bg-surface"], css_vars["--hw-bg-sidebar"])
