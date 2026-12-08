"""Settings._settings_descriptors(): built once per class, read-only, never shared with a subclass."""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import INT
from haywire.core.settings import NodeSettings, setting

pytestmark = pytest.mark.unit


class _Base(NodeSettings):
    a = setting[INT](1)


class _Child(_Base):
    b = setting[INT](2)


def test_a_subclass_gets_its_own_map_with_inherited_fields_first():
    _Base._settings_descriptors()
    assert list(_Child._settings_descriptors()) == ["a", "b"]
    assert list(_Base._settings_descriptors()) == ["a"]
