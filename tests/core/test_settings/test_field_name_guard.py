"""Field names may not collide with the framework's members on a bag.

A settings bag's attribute namespace belongs to the author's fields — they
become graph-JSON keys, TOML keys and panel labels. Every framework operation
is therefore `_`-prefixed, and a field may not be.

Before this guard, a field named `to_dict` shadowed the serializer and made
`BaseNode.to_dict()` raise `TypeError` when the graph was **saved** — silent at
declaration, fatal much later.
"""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import INT
from haywire.core.di.test_config import create_test_settings_registry
from haywire.core.settings import NodeSettings, setting

pytestmark = [pytest.mark.unit, pytest.mark.core]


def test_underscore_prefixed_field_is_rejected_at_class_definition():
    with pytest.raises(TypeError, match=r"_hidden"):

        class Bad(NodeSettings):
            _hidden = setting[INT](7, label="Hidden")


def test_a_field_colliding_with_internal_state_is_rejected():
    """`_set_keys` is a data descriptor collision that used to blow up with
    `AttributeError: 'int' object has no attribute 'add'` at construction.
    """
    with pytest.raises(TypeError, match=r"_set_keys"):

        class Bad4(NodeSettings):
            _set_keys = setting[INT](3)


def test_redeclaring_an_inherited_field_is_still_legal():
    """How a family node narrows a shared bag — `selection_bag()` does this."""

    class Base(NodeSettings):
        mode = setting[INT](1, label="Mode")

    class Narrowed(Base):
        mode = setting[INT](2, label="Mode (narrowed)")

    bag = Narrowed(registry=create_test_settings_registry())
    assert bag.mode == 2
