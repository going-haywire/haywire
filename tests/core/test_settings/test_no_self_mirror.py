"""``_mirror_key`` means only "mirrors ANOTHER setting". Persistent fields on
FrameworkSettings/LibrarySettings no longer stamp ``_mirror_key`` to their own
``_setting_key`` — their machinery keys off ``_setting_key`` + the
registry-owned cell. ``is_mirror`` collapses to ``bool(_mirror_key)``.
"""

from __future__ import annotations

from haywire.barn.builtin.types import FLOAT
from haywire.core.settings.descriptor import setting
from haywire.core.settings.registry import SettingsRegistry
from haywire.core.settings.settings_framework import FrameworkSettings


class _NoMirrorSchema(FrameworkSettings, namespace="test.nomirror"):
    threshold = setting[FLOAT](1.5, label="Threshold")


KEY = "test.nomirror.threshold"


def test_persistent_read_write_still_live_without_mirror_key():
    registry = SettingsRegistry()
    registry.register_schema(_NoMirrorSchema)
    bag = _NoMirrorSchema()

    assert bag.threshold == 1.5
    bag.threshold = 3.5  # persists via registry.set_global -> write-through
    assert bag.threshold == 3.5
    assert registry.cell_for(KEY).get_value() == 3.5
