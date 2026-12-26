"""A library or framework bag built with no registry reads the ambient settings registry (#659).

It takes the registry ``haywire.core.di.context`` holds when that registry registered the bag's
class, and none otherwise: then it reads its defaults, and building it raises nothing. A second
registry that registers the same class, as a second library system does, changes nothing for a
bag built afterwards.
"""

from __future__ import annotations

import pytest

from haybale_graph_editor.settings.node_skin_settings import NodeSkinSettings
from haybale_graph_editor.skins.split_skin import SplitNodeSkin
from haywire.barn.builtin.types import INT
from haywire.core.di import context as di_context
from haywire.core.di.context import set_settings_registry
from haywire.core.settings import setting
from haywire.core.settings.decorator import settings
from haywire.core.settings.registry import SettingsRegistry
from haywire.core.settings.settings_library import LibrarySettings
from haywire.ui.widget.factory import WidgetFactory
from haywire.ui.widget.registry import WidgetRegistry

pytestmark = pytest.mark.unit


def test_a_skin_built_after_a_second_registry_reads_the_ambient_one():
    """A skin is cached for every card, so it must read the studio's registry (#651).

    ``NodeSkin`` builds ``NodeSkinSettings()`` bare; the second registry stands in for the
    farmhand server's library system, which registers every library settings class too.
    """
    studio = SettingsRegistry()
    studio.register_schema(NodeSkinSettings)
    set_settings_registry(studio)
    SettingsRegistry().register_schema(NodeSkinSettings)

    skin = SplitNodeSkin(WidgetFactory(WidgetRegistry()))
    studio.set_global("ui.node.skin.fold_indent", 0)

    assert skin.FOLD_INDENT == 0


@settings(namespace="test.bare.unregistered", label="Unregistered")
class _Unregistered(LibrarySettings):
    level = setting[INT](5, label="Level")


@settings(namespace="test.bare.unregistered", label="Unregistered")
class _Replacement(LibrarySettings):
    """The same key as ``_Unregistered``, as a hot reload's new class has; its own default."""

    level = setting[INT](7, label="Level")


def _no_ambient(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(di_context, "_settings_registry", None)


def _an_ambient_with_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    set_settings_registry(SettingsRegistry())


def _an_ambient_with_another_class_under_the_key(monkeypatch: pytest.MonkeyPatch) -> None:
    registry = SettingsRegistry()
    registry.register_schema(_Replacement)
    set_settings_registry(registry)


@pytest.mark.parametrize(
    "ambient",
    [_no_ambient, _an_ambient_with_nothing, _an_ambient_with_another_class_under_the_key],
    ids=["no-ambient", "registered-nothing", "registered-another-class"],
)
def test_a_bag_the_ambient_never_registered_reads_its_default(ambient, monkeypatch):
    ambient(monkeypatch)

    assert _Unregistered().level == 5
