"""The example graphs this repository ships pass the share preflight's example check (#632)."""

from __future__ import annotations

from pathlib import Path

import pytest

from haywire.core.library.examples import check_example, examples_folder
from haywire.core.library.haybale_toml import read_raw

ROOT = Path(__file__).resolve().parents[2]


def _libraries() -> list[tuple[str, Path, Path]]:
    """Every barn library with an example folder: its haybale name, package root and example folder."""
    found = []
    for toml in sorted(ROOT.glob("barn/*/*/haybale.toml")):
        module_dir = toml.parent
        name = str(read_raw(module_dir).get("name") or module_dir.parent.name)
        folder = examples_folder(ROOT, module_dir, name)
        if folder is not None:
            found.append((name, module_dir.parent, folder))
    return found


EXAMPLES = [
    pytest.param(name, package, folder, file, id=f"{name}/{file.relative_to(folder).as_posix()}")
    for name, package, folder in _libraries()
    for file in sorted(folder.rglob("*.haywire"))
]


@pytest.mark.parametrize(("name", "package", "folder", "file"), EXAMPLES)
def test_a_shipped_example_works_where_its_library_is_installed(name, package, folder, file):
    # The library id is its haybale name: the check allows the library, haywire-core and the
    # package's declared dependencies.
    assert check_example(file, folder, name, name, package) == []
