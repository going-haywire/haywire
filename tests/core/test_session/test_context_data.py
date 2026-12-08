"""Tests for SessionContext.app_data (AppState) and SessionContext.data (SessionState)."""

from __future__ import annotations

from haywire.core.session.context import SessionContext
from haywire.core.state import (
    AppState,
    LibraryStateContainer,
    StateRegistry,
)


class FakeApp:
    """Minimal IProjectState stub for SessionContext construction."""

    def __init__(self, container: LibraryStateContainer) -> None:
        self.library_state_container = container


class TestSessionContextAppData:
    def test_app_data_resolves_to_container(self):
        from haywire.core.state.identity import LibraryStateClassIdentity

        class Pool(AppState):
            value: int = 42

        Pool.class_identity = LibraryStateClassIdentity(
            class_name="Pool",
            module=__name__,
            registry_id="Pool",
            registry_key="test:state:Pool",
            label="Pool",
        )

        container = LibraryStateContainer(StateRegistry())
        instance = Pool()
        container._app[Pool.class_identity.registry_key] = instance
        container._class_by_registry_key[Pool.class_identity.registry_key] = Pool

        app = FakeApp(container)
        ctx = SessionContext(session_id="s1", app=app)  # type: ignore[arg-type]

        assert ctx.app_data[Pool] is instance


class TestSessionContextSessionData:
    def test_session_context_no_longer_has_metadata(self):
        """`metadata` field removed in v1; this is the regression test."""
        container = LibraryStateContainer(StateRegistry())
        app = FakeApp(container)
        ctx = SessionContext(session_id="s1", app=app)  # type: ignore[arg-type]

        assert not hasattr(ctx, "metadata")
