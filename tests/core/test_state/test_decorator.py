"""Tests for the @state decorator."""

from __future__ import annotations

import pytest

from haywire.core.state import AppState, state


@pytest.mark.unit
class TestStateDecorator:
    def test_registry_id_overrides_class_name(self):
        @state(registry_id="CustomId")
        class _SomeName(AppState):
            pass

        assert _SomeName.class_identity.registry_id == "CustomId"
        # Registry key uses the override.
        assert _SomeName.class_identity.registry_key.endswith(":state:CustomId")

    def test_rejects_non_state_class(self):
        class _NotAState:
            pass

        with pytest.raises(TypeError, match="@state"):
            state()(_NotAState)  # type: ignore[type-var]

    def test_rejects_bare_library_state_subclass(self):
        from haywire.core.state import LibraryState

        # A subclass of LibraryState that's neither AppState nor SessionState
        # should be rejected — only the concrete bases are valid scopes.
        class _BareMarker(LibraryState):
            pass

        with pytest.raises(TypeError, match="@state"):
            state()(_BareMarker)  # type: ignore[type-abstract]
