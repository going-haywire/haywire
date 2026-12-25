"""Test that the ambient SessionManager global behaves like its peers."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

import haywire.core.di.context as ctx_mod


@pytest.fixture(autouse=True)
def no_session_manager(monkeypatch: pytest.MonkeyPatch) -> None:
    """Start each test with no manager set, and put the worker's back after it (#678).

    A manager left set, a mock among them, is what a later test of the worker gets.
    """
    monkeypatch.setattr(ctx_mod, "_session_manager", None)


def test_get_raises_before_set():
    from haywire.core.di.context import get_session_manager

    with pytest.raises(RuntimeError, match="SessionManager"):
        get_session_manager()


def test_set_then_get_returns_same_instance():
    from haywire.core.di.context import get_session_manager, set_session_manager

    sm = MagicMock()
    set_session_manager(sm)
    assert get_session_manager() is sm


def test_set_overwrites_previous():
    from haywire.core.di.context import get_session_manager, set_session_manager

    sm1 = MagicMock()
    sm2 = MagicMock()
    set_session_manager(sm1)
    set_session_manager(sm2)
    assert get_session_manager() is sm2
