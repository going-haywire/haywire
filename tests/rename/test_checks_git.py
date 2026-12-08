"""Clean-tree gate and the write-access probe."""

from __future__ import annotations

import pytest


@pytest.mark.unit
def test_write_access_checks_PARENT_for_dir_renames(tmp_path):
    """Renaming a directory needs write on its PARENT, not on itself."""
    from haywire_studio.packaging.rename.checks import check_write_access

    parent = tmp_path / "locked"
    parent.mkdir()
    target = parent / "lib"
    target.mkdir()
    parent.chmod(0o500)  # r-x: target is writable, its parent is not
    try:
        assert check_write_access([], [target]), "must inspect the parent, not the target"
    finally:
        parent.chmod(0o700)
