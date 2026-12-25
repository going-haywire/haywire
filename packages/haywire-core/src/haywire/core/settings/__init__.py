# haywire/core/settings/__init__.py
"""Settings system — global registry, TOML persistence, and public node-author API.

Public API for node authors:
    from haywire.core.settings import Settings, setting, Color, Icon

    class filter(Settings):
        strength = setting[FLOAT](0.5, min=0.0, max=1.0, label='Strength')

Framework / library internals:
    SettingsRegistry    — TOML resolution chain + LibrarySettings
    FrameworkSettings   — base for haywire-core/studio built-in settings schemas only;
                          not for node or library authors
    LibrarySettings     — base for library-wide TOML settings
    @settings           — decorator for LibrarySettings auto-discovery
"""

from __future__ import annotations

from .settings import Settings, bag, settings_fields, subscribe, unsubscribe
from .settings_node import NodeSettings
from .settings_graph import GraphSettings
from .settings_edge import EdgeSettings
from .descriptor import setting, shadow, watch, graph, Promotable, UiState
from .base import SettingDescriptor
from .value import SettingValue
from .types import Color, Icon, Mat3, Mat4, Vec2i, Vec3i, Vec4i, Vec2f, Vec3f, Vec4f, get_vec_meta
from .registry import SettingsRegistry
from .settings_library import LibrarySettings
from .settings_framework import FrameworkSettings
from .decorator import SettingsClassIdentity, settings

__all__ = [
    # Node-author API
    "Settings",
    "NodeSettings",
    "GraphSettings",
    "EdgeSettings",
    "setting",
    "shadow",
    "watch",
    "graph",
    "Promotable",
    "UiState",
    "SettingDescriptor",
    "bag",
    "settings_fields",
    "subscribe",
    "unsubscribe",
    "Color",
    "Icon",
    "Vec2i",
    "Vec3i",
    "Vec4i",
    "Vec2f",
    "Vec3f",
    "Mat3",
    "Mat4",
    "Vec4f",
    "get_vec_meta",
    # Framework internals
    "SettingValue",
    "SettingsRegistry",
    "LibrarySettings",
    "FrameworkSettings",
    "SettingsClassIdentity",
    "settings",
]
