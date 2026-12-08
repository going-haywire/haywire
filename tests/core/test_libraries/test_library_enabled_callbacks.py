"""LibraryRegistry post-enable callbacks.

Tests for ``add_library_enabled_callback`` + ``_fire_library_enabled`` —
the mechanism that lets ``LibraryStateContainer`` learn "library X
finished registering its components" so it can catch up on X's state
classes per-library instead of reacting to per-folder batch events
mid-enable.

These tests bypass ``BaseLibrary``'s abstract methods by mocking the
library instance; the registry's callback logic doesn't read anything
beyond ``library.enable()`` and ``library.identity.label``.
"""

from __future__ import annotations

from unittest.mock import MagicMock

from haywire.core.library.registry import LibraryRegistry


def make_library_mock(library_id: str = "midi") -> MagicMock:
    """Build a stand-in BaseLibrary: only enable() and identity are read."""
    lib = MagicMock()
    lib.identity.name = library_id
    lib.identity.label = library_id.capitalize()
    return lib


class TestAddLibraryEnabledCallback:
    def test_multiple_callbacks_preserved_in_registration_order(self):
        reg = LibraryRegistry()
        order: list[str] = []

        def cb1(_lib):
            order.append("cb1")

        def cb2(_lib):
            order.append("cb2")

        def cb3(_lib):
            order.append("cb3")

        reg.add_library_enabled_callback(cb1)
        reg.add_library_enabled_callback(cb2)
        reg.add_library_enabled_callback(cb3)

        # Use _fire_library_enabled directly — that's what tests target.
        reg._fire_library_enabled(make_library_mock())

        assert order == ["cb1", "cb2", "cb3"]


class TestFireLibraryEnabled:
    def test_callback_exception_is_logged_and_does_not_stop_other_callbacks(self, caplog):
        reg = LibraryRegistry()
        order: list[str] = []

        def bad_cb(_lib):
            order.append("bad")
            raise RuntimeError("intentional test failure")

        def good_cb(_lib):
            order.append("good")

        reg.add_library_enabled_callback(bad_cb)
        reg.add_library_enabled_callback(good_cb)

        # Should not raise.
        with caplog.at_level("ERROR"):
            reg._fire_library_enabled(make_library_mock())

        assert order == ["bad", "good"]
        assert any("post-enable callback" in rec.message for rec in caplog.records)


class TestEnableAllLibrariesFiresCallbacks:
    def test_callback_fires_after_each_library_enable(self):
        reg = LibraryRegistry()
        order: list[str] = []

        lib_a = make_library_mock("a")
        lib_b = make_library_mock("b")

        # Library.enable() records its own invocation order so we can prove
        # the callback fires AFTER it (not before).
        def enable_a():
            order.append("a-enable")

        def enable_b():
            order.append("b-enable")

        lib_a.enable.side_effect = enable_a
        lib_b.enable.side_effect = enable_b

        reg._libraries["a"] = lib_a
        reg._libraries["b"] = lib_b

        def cb(library):
            order.append(f"{library.identity.name}-callback")

        reg.add_library_enabled_callback(cb)
        reg.enable_all_libraries()

        # Each library's enable() runs BEFORE its callback fires.
        assert order == [
            "a-enable",
            "a-callback",
            "b-enable",
            "b-callback",
        ]


class TestEnableLibraryFiresCallback:
    def test_unknown_library_does_not_fire_callbacks(self):
        reg = LibraryRegistry()
        captured: list[str] = []

        def cb(library):
            captured.append(library.identity.name)

        reg.add_library_enabled_callback(cb)
        ok = reg.enable_library("does-not-exist")

        assert ok is False
        assert captured == []
