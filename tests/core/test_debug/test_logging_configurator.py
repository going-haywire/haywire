# tests/core/test_debug/test_logging_configurator.py
"""Tests for LoggingConfigurator — applies DebugSettings log levels to Python logging."""

from __future__ import annotations

import logging

import pytest

from haywire.core.debug.configurator import _GROUP_MAP, _ROOT_NAMESPACE, LoggingConfigurator
from haywire.core.debug.debug_settings import DebugSettings
from haywire.core.settings.registry import SettingsRegistry

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_registry() -> SettingsRegistry:
    """Create a fresh SettingsRegistry with DebugSettings registered."""
    registry = SettingsRegistry()
    registry.register_schema(DebugSettings)
    DebugSettings._registry = registry
    return registry


def _make_configurator(registry: SettingsRegistry) -> tuple[LoggingConfigurator, DebugSettings]:
    settings = DebugSettings()
    configurator = LoggingConfigurator(registry, settings)
    return configurator, settings


# ---------------------------------------------------------------------------
# Construction: initial levels applied
# ---------------------------------------------------------------------------


class TestInitialApplication:
    def test_group_logger_outside_haywire_tree_inherits_global_baseline(self):
        """Regression: namespaces like 'mcp' aren't descendants of 'haywire', so
        Python's own logger-tree inheritance can't carry the baseline to them —
        the configurator must set their level explicitly.
        """
        registry = _make_registry()
        registry.set_global("debug.log_level", "ERROR")
        _make_configurator(registry)
        assert logging.getLogger("mcp").level == logging.ERROR


# ---------------------------------------------------------------------------
# Reactive: settings changes applied after construction
# ---------------------------------------------------------------------------


class TestReactiveUpdates:
    def test_root_level_change_propagates_to_inherited_groups(self):
        """Regression: changing the global baseline after construction must
        update every namespace still set to inherit — including ones outside
        the 'haywire' logger tree, which Python's own inheritance can't reach.
        """
        registry = _make_registry()
        _, debug = _make_configurator(registry)
        assert logging.getLogger("mcp").level == logging.WARNING
        debug.log_level = "ERROR"
        assert logging.getLogger("mcp").level == logging.ERROR
        assert logging.getLogger("haywire.core.graph").level == logging.ERROR


# ---------------------------------------------------------------------------
# Teardown: restore logger levels so tests don't bleed into each other
# ---------------------------------------------------------------------------


@pytest.fixture(autouse=True)
def restore_logger_levels():
    """Reset haywire logger levels before and after each test."""
    loggers = [_ROOT_NAMESPACE] + list(_GROUP_MAP.values())
    saved = {name: logging.getLogger(name).level for name in loggers}
    yield
    for name, level in saved.items():
        logging.getLogger(name).level = level
    # Also clear DebugSettings class-level registry so tests are isolated
    DebugSettings._registry = None
