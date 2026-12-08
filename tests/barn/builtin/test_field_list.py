"""FIELD_LIST values and the registry's list of types a field can have."""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import FIELD_LIST, FLOAT, INT, is_valid_field_key


@pytest.mark.unit
class TestKeysAndValues:
    @pytest.mark.parametrize(
        ("key", "ok"),
        [
            ("t", True),
            ("cam_1", True),
            ("T", True),
            ("0", True),
            ("", False),
            ("a b", False),
            ("a:b", False),
            ("a-b", False),
            ("é", False),
            ("a\n", False),
        ],
    )
    def test_key_rule(self, key, ok):
        assert is_valid_field_key(key) is ok

    def test_from_dict_drops_bad_and_duplicate_keys_without_raising(self):
        r = {"registry_key": "haywire-core:type:INT"}
        data = {
            "entries": [
                {"key": "a", "recipe": r},
                {"key": "a", "recipe": r},
                {"key": "b c", "recipe": r},
                {"key": "d"},
                {"key": "e", "recipe": "junk"},
                "junk",
            ]
        }
        assert [e.key for e in FIELD_LIST.from_dict(data).entries] == ["a"]

    @pytest.mark.parametrize("data", ["junk", None, {}, {"entries": "junk"}, {"entries": None}])
    def test_from_dict_tolerates_anything(self, data):
        assert FIELD_LIST.from_dict(data).entries == ()

    def test_round_trip_and_equality(self):
        one = FIELD_LIST().with_added("a", INT).with_added("b", FLOAT)
        assert FIELD_LIST.from_dict(one.to_dict()) == one
        assert one.without("a").without("b") == FIELD_LIST()
        assert one.without("missing") == one
