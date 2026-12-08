"""External editor command building."""

from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_build_command_substitutes_file_and_line():
    from haywire.ui.utils import _build_external_editor_command

    cmd = _build_external_editor_command("code --goto {file}:{line}", "/tmp/a.py", 42)
    assert cmd == ["code", "--goto", "/tmp/a.py:42"]


def test_build_command_without_placeholders_appends_file():
    from haywire.ui.utils import _build_external_editor_command

    # A template with no {file} still gets the path as the last arg.
    cmd = _build_external_editor_command("myeditor", "/tmp/a.py", 5)
    assert cmd == ["myeditor", "/tmp/a.py"]
