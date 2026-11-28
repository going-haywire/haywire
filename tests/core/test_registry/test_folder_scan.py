"""Which files a registry's folder scan hands on to be imported."""

from __future__ import annotations

from pathlib import Path

import pytest

from haywire.core.registry.folder_scan import FolderScanMixin

pytestmark = pytest.mark.unit


def _names(paths: list[Path]) -> set[str]:
    return {path.name for path in paths}


@pytest.mark.parametrize("name", ["audio_devices_state.py", "dev_tools.py", "blur_dev.py", "plain.py"])
def test_a_file_is_scanned_whatever_its_name(tmp_path, name):
    (tmp_path / name).write_text("")

    assert _names(FolderScanMixin().folder_scan_for_pyfiles(str(tmp_path))) == {name}


def test_init_files_are_left_out_and_subfolders_scanned(tmp_path):
    (tmp_path / "__init__.py").write_text("")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "__init__.py").write_text("")
    (tmp_path / "sub" / "dev_node.py").write_text("")

    assert _names(FolderScanMixin().folder_scan_for_pyfiles(str(tmp_path))) == {"dev_node.py"}


def test_explicit_exclude_patterns_still_leave_files_out(tmp_path):
    for name in ("keep.py", "test_skip.py"):
        (tmp_path / name).write_text("")

    scanned = FolderScanMixin().folder_scan_for_pyfiles(str(tmp_path), exclude_patterns=["test_"])

    assert _names(scanned) == {"keep.py"}
