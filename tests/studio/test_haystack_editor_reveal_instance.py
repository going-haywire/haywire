"""HaystackEditor brings forward the document holding a revealed graph, opening its tab if needed."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast
from unittest.mock import MagicMock

import pytest

pytestmark = pytest.mark.unit


def _make_editor_and_context():
    from haybale_haystack.editors.haystack_editor import HaystackEditor
    from haywire.ui.editor.wrapper import EditorWrapper

    editor = HaystackEditor(cast(EditorWrapper, object()))
    session = SimpleNamespace(session_id="sess-1", publish=MagicMock())
    app_data = MagicMock()
    context = SimpleNamespace(app=None, session=session, app_data=app_data, data=MagicMock())
    return editor, context, app_data


def test_no_matching_container_is_noop():
    from haywire.core.signals import RevealGraphInstance

    editor, context, app_data = _make_editor_and_context()
    app_data.__getitem__.return_value.all_containers.return_value = []

    editor._on_reveal_graph_instance_reopen(context, RevealGraphInstance(graph_id="webcam"))

    context.session.publish.assert_not_called()


def _document_with_interior():
    """A document ``webcam`` holding a Group whose interior holds a nested Group ``deep``."""
    deep = SimpleNamespace(graph_id="deep", subgraphs={})
    group = SimpleNamespace(graph_id="group", subgraphs={"sg_deep": deep})
    return SimpleNamespace(
        editor=SimpleNamespace(graph=SimpleNamespace(graph_id="webcam", subgraphs={"sg_group": group})),
        binding_id="/tmp/webcam.haywire",
        display_name="webcam",
    )


def test_a_graph_inside_a_closed_interior_reveals_its_document():
    from haywire.core.signals import RevealGraphInstance

    editor, context, app_data = _make_editor_and_context()
    app_data.__getitem__.return_value.all_containers.return_value = [_document_with_interior()]

    editor._on_reveal_graph_instance_reopen(context, RevealGraphInstance(graph_id="deep", node_id="n1"))

    assert context.session.publish.call_count == 1
    assert context.session.publish.call_args[0][0].binding_id == "/tmp/webcam.haywire"
