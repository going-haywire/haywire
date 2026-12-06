"""The marketplace canon's contract: no other package needs haybale-marketplace, which registers as usual."""

from __future__ import annotations

import ast
import tomllib
from pathlib import Path

import pytest

from haywire.core.farmhand import FarmhandRegistry
from haywire.core.state import StateRegistry
from haywire.ui.editor.registry import EditorRegistry

REPO = Path(__file__).resolve().parents[2]
_MARKETPLACE = REPO / "barn" / "haybale-marketplace"


def _other_packages() -> list[Path]:
    barn = [
        p
        for p in sorted((REPO / "barn").iterdir())
        if (p / "pyproject.toml").is_file() and p != _MARKETPLACE
    ]
    return barn + sorted(p for p in (REPO / "packages").iterdir() if (p / "pyproject.toml").is_file())


def _imports_marketplace(path: Path) -> bool:
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import) and any(
            a.name.split(".")[0] == "haybale_marketplace" for a in node.names
        ):
            return True
        if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] == "haybale_marketplace":
            return True
    return False


@pytest.mark.unit
def test_no_other_package_imports_the_marketplace() -> None:
    offenders = [
        str(py.relative_to(REPO))
        for package in _other_packages()
        for py in package.rglob("*.py")
        if "__pycache__" not in py.parts and _imports_marketplace(py)
    ]

    assert offenders == []


@pytest.mark.unit
def test_no_other_package_depends_on_the_marketplace() -> None:
    dependents = []
    for package in _other_packages():
        project = tomllib.loads((package / "pyproject.toml").read_text(encoding="utf-8")).get("project", {})
        if any(dep.startswith("haybale-marketplace") for dep in project.get("dependencies", [])):
            dependents.append(package.name)

    assert dependents == []


@pytest.mark.unit
def test_the_marketplace_depends_on_the_studio() -> None:
    project = tomllib.loads((_MARKETPLACE / "pyproject.toml").read_text(encoding="utf-8"))["project"]

    assert any(dep.startswith("haybale-studio") for dep in project["dependencies"])


@pytest.mark.integration
def test_its_library_fills_the_state_editor_and_farmhand_registries(library_system) -> None:
    injector = library_system.injector

    assert injector.get(StateRegistry).has("haybale-marketplace:state:LibraryManagerState")
    assert injector.get(EditorRegistry).has("haybale-marketplace:editor:LibraryBrowserEditor")
    assert injector.get(FarmhandRegistry).has("haybale-marketplace:farmhand:list_available")
