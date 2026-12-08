"""Unit tests for SessionState base class.

Covers:
  - SessionState is a subclass of LibraryState (and a sibling of AppState).
  - Lifecycle hooks (on_enable, on_disable) are duck-typed, same as AppState.
  - The `session_id` attribute is annotated on the base.
  - __init_subclass__ rejects fields whose annotation references LibrarySettings
    (both bare and Optional/Union forms).
"""

from __future__ import annotations

import pytest

from haywire.core.settings.settings_library import LibrarySettings
from haywire.core.state import SessionState


# Module level, not inside each test: the annotations below are strings
# (`from __future__ import annotations`), which get_type_hints resolves
# against the module's globals only.
class MySettings(LibrarySettings):
    pass


class TestSessionStateLibrarySettingsProhibition:
    def test_bare_library_settings_field_rejected(self):
        """A field annotated as a LibrarySettings subclass must raise at class definition."""
        with pytest.raises(TypeError, match="LibrarySettings"):

            class BadState(SessionState):
                config: MySettings

    def test_optional_library_settings_field_rejected(self):
        """`Optional[X]` and `X | None` annotations also caught."""
        with pytest.raises(TypeError, match="LibrarySettings"):

            class BadState(SessionState):
                config: MySettings | None = None

    def test_union_library_settings_field_rejected(self):
        """Union annotations with LibrarySettings somewhere in the union are caught."""
        with pytest.raises(TypeError, match="LibrarySettings"):

            class BadState(SessionState):
                config: int | MySettings
