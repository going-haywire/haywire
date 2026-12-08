"""Tests for the PostInstallHints dataclass used by the post-install UX."""

from __future__ import annotations

import pytest

from haywire.core.library.identity import LibraryReloadAction
from haywire.ui.modals.install_progress_modal import PostInstallHints


@pytest.mark.unit
def test_merge_keeps_the_more_demanding_action():
    """One install can import several libraries; the heaviest ask wins."""
    a = PostInstallHints(LibraryReloadAction.REFRESH)
    b = PostInstallHints(LibraryReloadAction.RESTART)
    assert a.merge(b).action is LibraryReloadAction.RESTART
    assert b.merge(a).action is LibraryReloadAction.RESTART
