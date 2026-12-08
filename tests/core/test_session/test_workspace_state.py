# tests/core/test_session/test_workspace_state.py
"""Tests for the simplified WorkspaceManager (dumb file I/O)."""

from __future__ import annotations

from haywire.core.session.workspace.manager import WorkspaceManager


class TestWorkspaceManagerLoad:
    def test_corrupt_file_falls_back_to_empty(self, tmp_path):
        state_file = tmp_path / ".haywire" / "workspace_state.json"
        state_file.parent.mkdir()
        state_file.write_text("{ not valid json")
        wm = WorkspaceManager(project_path=tmp_path)
        assert wm.snapshot == {}


class TestWorkspaceManagerSave:
    def test_roundtrip(self, tmp_path):
        wm1 = WorkspaceManager(project_path=tmp_path)
        payload = {
            "haystack": "proj",
            "left": {"active_key": "ed:browser", "visible": False, "size": 200, "editors": []},
            "main": {
                "active_key": "ed:graph::/tmp/a.haywire",
                "editors": [{"key": "ed:graph", "payload": "/tmp/a.haywire", "label": "a.haywire"}],
            },
            "bottom": {"active_key": "ed:console", "visible": True, "size": 300, "editors": []},
            "right": {"active_key": "ed:props", "visible": True, "size": 350, "editors": []},
        }
        wm1.save(payload)
        wm2 = WorkspaceManager(project_path=tmp_path)
        assert wm2.snapshot == payload
