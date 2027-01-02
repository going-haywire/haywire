"""scripts/test_seams.py: what it counts, and that a count may fall but not rise."""

from __future__ import annotations

from pathlib import Path

import pytest

from scripts.test_seams import bag_api, count, rises

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("source", "kind"),
    [
        ("editor._apply(action)", "private"),
        ("mod._helper", "private"),
        ("Editor.__new__(Editor)", "new"),
        ("m = MagicMock()", "mocks"),
        ("m = mock.create_autospec(Thing)", "mocks"),
        ("m.assert_called_once_with(1)", "call_asserts"),
        ("assert m.call_count == 2", "call_asserts"),
    ],
)
def test_each_way_around_a_seam_is_counted(source, kind):
    assert count(source) == {kind: 1}


@pytest.mark.parametrize(
    "source",
    ["self._state", "cls._registry", "obj.__class__", "obj.__dict__", "obj.public()", "_helper()"],
)
def test_own_members_dunders_and_public_names_are_not_counted(source):
    assert not +count(source)


def test_a_count_may_fall_but_not_rise_or_appear():
    base = {"tests/a.py": {"mocks": 2}}

    assert rises({"tests/a.py": {"mocks": 1}}, base) == []
    assert rises({"tests/a.py": {"mocks": 3}}, base) == ["tests/a.py: mocks 2 -> 3"]
    assert rises({"tests/b.py": {"new": 1}}, base) == ["tests/b.py: new 0 -> 1"]


@pytest.fixture
def bag_tree(tmp_path: Path) -> tuple[Path, Path]:
    """A small source tree: a ``Settings`` class and the production and test code that reads it."""
    settings = tmp_path / "packages" / "core" / "settings.py"
    settings.parent.mkdir(parents=True)
    settings.write_text(
        "class Settings:\n"
        '    """A bag. ``_announce(name)`` tells the panel; a node\'s ``self._on_scale`` hears it."""\n'
        "    def __init__(self): self._write_local()\n"
        "    def _announce(self, name): pass\n"
        "    def _to_dict(self): return {}\n"
        "    def _write_local(self): pass\n"
        "    def _resolve(self): pass\n"
        "    def public(self): pass\n"
        "def _helper(bag): return bag._write_local()\n"
        "class Other:\n"
        "    def _apply(self): pass\n"
    )
    user = tmp_path / "barn" / "lib" / "user.py"
    user.parent.mkdir(parents=True)
    user.write_text(
        "def save(bag, action, other):\n"
        "    action._resolve()\n"
        "    other._apply()\n"
        "    return bag._to_dict()\n"
        "class Bag:\n"
        "    def go(self): self._write_local()\n"
    )
    test = tmp_path / "barn" / "lib" / "tests" / "test_user.py"
    test.parent.mkdir()
    test.write_text("def test_write(bag): bag._write_local()\n")
    return settings, tmp_path


def test_the_bag_api_is_what_settings_documents_or_production_reads_from_outside(bag_tree):
    settings, root = bag_tree

    # _to_dict: read from outside; _announce: named by the Settings docstring, read nowhere.
    # _write_local: read only in its own file, on self, or from a test; _resolve: _NOT_BAG_API;
    # _apply, _on_scale: no Settings method; __init__: a dunder.
    assert bag_api(settings, [root / "packages", root / "barn"]) == {"_to_dict", "_announce"}


def test_a_bag_framework_method_is_not_counted(bag_tree):
    settings, root = bag_tree
    exempt = bag_api(settings, [root / "packages", root / "barn"])

    assert not +count("assert bag._to_dict() == {}", exempt)


def test_a_method_the_settings_docstring_names_is_not_counted(bag_tree):
    settings, root = bag_tree
    exempt = bag_api(settings, [root / "packages", root / "barn"])

    # No production code reads _announce: the docstring alone makes it the bag's API.
    assert not +count("bag._announce('scale')", exempt)


@pytest.mark.parametrize(
    "source",
    [
        "bag._write_local(1)",  # a Settings method production reads only inside its file
        "editor._apply(action)",  # a private name no Settings method has
        "node._on_scale(1)",  # a name the Settings docstring gives that no Settings method has
    ],
)
def test_other_private_reads_are_still_counted(bag_tree, source):
    settings, root = bag_tree
    exempt = bag_api(settings, [root / "packages", root / "barn"])

    assert count(source, exempt) == {"private": 1}
