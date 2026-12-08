"""Error → component/file navigation helpers (studio)."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


def test_navigation_helpers_write_no_session_state():
    """The claim rule lives in the answering editor's @reveal_on hook, which
    runs before the reveal. A helper that ALSO wrote context would be a second
    copy of that rule, free to disagree — which is exactly how open_file_in_studio
    used to bypass CodeEditor's extension veto.
    """
    from haybale_studio.editors.error_navigation import (
        open_component_docs,
        open_component_source,
        open_file_in_studio,
    )

    for call in (
        lambda c: open_component_source("lib:node:Foo", c),
        lambda c: open_component_docs("lib:node:Foo", c),
        lambda c: open_file_in_studio("/tmp/thing.py", 12, c),
    ):
        ctx = MagicMock()
        ctx.active_component = None
        ctx.active_file = None
        call(ctx)
        assert ctx.active_component is None
        assert ctx.active_file is None


def test_open_file_in_studio_routes_a_vetoed_extension_to_the_hook():
    """The bug this conversion fixed: a non-editable path used to be revealed
    into the CodeEditor directly, bypassing the veto. Now it travels as a
    RevealSource that CodeEditor declines.
    """
    from haybale_studio.editors.code_editor import CodeEditor
    from haybale_studio.editors.error_navigation import open_file_in_studio

    ctx = MagicMock()
    open_file_in_studio("/tmp/thing.bin", None, ctx)
    published = ctx.session.publish.call_args[0][0]

    hook_ctx = MagicMock()
    hook_ctx.active_file = None
    assert CodeEditor._on_reveal_source(hook_ctx, published) is False
    assert hook_ctx.active_file is None


# ---------------------------------------------------------------------------
# @reveal_on — the seam that keeps core off the barn libraries
#
# Core UI can know a registry key or a path, but not an editor class: naming
# one would mean haywire-core importing a barn library, the dependency arrow
# backwards (.insights/project_app_library_dependency_direction.md). So core
# publishes a bare RevealSignal and the editor CLASS that declared @reveal_on
# claims it. Class-level, so it works with no instance alive — which is the
# whole reason CodeEditor (opens=ON_PAYLOAD) can answer at all.
# ---------------------------------------------------------------------------


def test_code_editor_hook_vetoes_an_extension_it_cannot_edit():
    """A veto means "not mine" — and it must leave no half-applied navigation
    behind, so active_file stays untouched.
    """
    from haybale_studio.editors.code_editor import CodeEditor
    from haywire.core.signals import RevealSource

    ctx = MagicMock()
    ctx.active_file = None
    proceed = CodeEditor._on_reveal_source(ctx, RevealSource(binding_id="/tmp/thing.bin"))

    assert proceed is False
    assert ctx.active_file is None
