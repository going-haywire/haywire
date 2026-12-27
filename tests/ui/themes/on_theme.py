"""Themes registered as a library registers them (CS-V2, V3).

A library's themes are modules in its ``themes`` folder; ``ThemeRegistry.add_folder`` scans the
folder, as the library's ``register_components`` does. ``write_theme_library`` writes such a library
under a folder of the test's own, its package named so that no other test's modules meet it in
``sys.modules``, and scans it into a real ``ThemeRegistry``. Each module's source starts with
``PRELUDE``, the imports a theme module of a library has (``theme-canon.md``).

    lib = write_theme_library(root, {"dark": PRELUDE + '''
        @theme(theme_type="workbench", label="Dark")
        class Dark(BaseTheme):
            bg_page = "#111111"
    '''})
    lib.registry.get_workbench(lib.key("Dark"))
    drop_theme_library(lib)
"""

from __future__ import annotations

import sys
import textwrap
import uuid
from dataclasses import dataclass
from pathlib import Path

from haywire.core.di.context import get_error_ledger
from haywire.core.library.identity import LibraryIdentity
from haywire.ui.themes.registry import ThemeRegistry

PRELUDE = """\
from haywire.api import BaseTheme, theme
"""

# The package's ``Library`` names the library its themes belong to, as a library's package does:
# ``@theme`` reads it for the registry key.
_INIT = """\
from haywire.core.library.identity import LibraryIdentity


class Library:
    class_identity = LibraryIdentity(
        name={name!r}, label={name!r}, folder_path={folder!r}, module_name={name!r}
    )
"""


@dataclass
class ThemeLibrary:
    """A library's themes in a ``ThemeRegistry``, scanned from the modules of its ``themes`` folder."""

    registry: ThemeRegistry
    identity: LibraryIdentity
    folder: Path  # the ``themes`` folder
    root: Path  # the folder on ``sys.path`` that holds the package
    failures: list[str]  # what the error ledger recorded during the scan: each message

    def key(self, registry_id: str) -> str:
        """The key of the library's theme ``registry_id``: ``<library>:theme:<id>`` (ADR 0031, 4)."""
        return f"{self.identity.name}:theme:{registry_id}"


def write_theme_library(root: Path, modules: dict[str, str]) -> ThemeLibrary:
    """Write ``modules`` (file stem to source) as a library's ``themes`` folder under ``root``; scan it.

    The registry is a new ``ThemeRegistry``: a test reads only its own library's themes, and the
    session library system's registry is left as it was. What the scan reported to the error ledger,
    as a library's import failure is reported, is kept in ``failures``.
    """
    package = f"haybale_themetest_{uuid.uuid4().hex[:12]}"
    package_dir = root / package
    folder = package_dir / "themes"
    folder.mkdir(parents=True)
    (package_dir / "__init__.py").write_text(_INIT.format(name=package, folder=str(package_dir)))
    (folder / "__init__.py").write_text("")
    for stem, source in modules.items():
        (folder / f"{stem}.py").write_text(textwrap.dedent(source))
    sys.path.insert(0, str(root))
    identity = LibraryIdentity(
        name=package, label=package, folder_path=str(package_dir), module_name=package
    )
    registry = ThemeRegistry()
    ledger = get_error_ledger()
    since = ledger.current_seq
    registry.add_folder(str(folder), identity)
    failures = [entry.message for entry in ledger.query(since_seq=since).entries]
    return ThemeLibrary(registry=registry, identity=identity, folder=folder, root=root, failures=failures)


def drop_theme_library(library: ThemeLibrary) -> None:
    """Take the library's themes out of its registry, forget its modules and its folder on ``sys.path``."""
    library.registry.remove_folder(str(library.folder), library.identity)
    package = library.identity.module_name
    for name in [m for m in list(sys.modules) if m == package or m.startswith(package + ".")]:
        del sys.modules[name]
    sys.path.remove(str(library.root))
