"""Unit tests for StateRegistry."""

from __future__ import annotations

from haywire.core.library.identity import LibraryIdentity
from haywire.core.state import AppState
from haywire.core.state.registry import StateRegistry


def make_lib_identity(lib_id: str = "midi") -> LibraryIdentity:
    """Build a minimal LibraryIdentity for tests."""
    return LibraryIdentity(
        name=lib_id,
        label=lib_id.capitalize(),
        version="0.0.1",
        linked_libraries=[],
        module_name=f"haybale_{lib_id}",
        folder_path="",
    )


class TestGetClassesForLibrary:
    def test_filters_out_other_libraries(self):
        class MidiState(AppState):
            pass

        class AudioState(AppState):
            pass

        reg = StateRegistry()
        midi = make_lib_identity("midi")
        audio = make_lib_identity("audio")
        midi_key = reg._register_class(MidiState, midi)
        reg._register_class(AudioState, audio)

        result = reg.get_classes_for_library(midi)
        assert result == {midi_key: MidiState}

    def test_filters_by_library_id_not_object_identity(self):
        """Hot-reload may produce a fresh LibraryIdentity instance with the
        same id. The filter must compare by id string, not Python identity.
        """

        class MyState(AppState):
            pass

        reg = StateRegistry()
        first = make_lib_identity("midi")
        reg._register_class(MyState, first)

        # New LibraryIdentity instance — same id, different Python object.
        second = make_lib_identity("midi")
        assert second is not first

        result = reg.get_classes_for_library(second)
        assert MyState in result.values()
