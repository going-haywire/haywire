"""Which library verbs apply to a library, and whether each is allowed.

One home for the rules the Library Detail header and the Marketplace list rows
both render: a library is enabled, disabled, uninstalled, installed or updated
only where these rules allow it, and a blocked verb carries the sentence that
says why.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING

from haywire.core.library.haybale import Haybale
from haywire.core.library.info import LibraryInfo

if TYPE_CHECKING:
    from haybale_marketplace.library_manager import LibraryManager
    from haybale_marketplace.library_origin import LibraryOrigin

logger = logging.getLogger(__name__)

ENABLE = "enable"
DISABLE = "disable"
UNINSTALL = "uninstall"
INSTALL = "install"
UPDATE = "update"


@dataclass(frozen=True)
class Verb:
    """One verb offered for a library.

    Attributes:
        allowed: Whether the verb may run now.
        block_reason: Why it may not, as the sentence shown to the user; None when allowed.
    """

    allowed: bool
    block_reason: str | None = None


_ALLOWED = Verb(allowed=True)


def _blocked(reason: str) -> Verb:
    return Verb(allowed=False, block_reason=reason)


def should_block_install_for_os(haybale: Haybale) -> str | None:
    """The reason *haybale* cannot be installed on this OS, or None when it can.

    A haybale with an empty ``os`` list supports every platform.
    """
    from haywire.core.marketstall import haybale_supports_current_os

    if haybale_supports_current_os(haybale):
        return None
    targets = ", ".join(getattr(haybale, "os", []) or [])
    return f"Not available on this OS; this library targets: {targets}."


def update_available(info: LibraryInfo, catalog_row: Haybale | None) -> bool:
    """Whether the catalogue offers a newer version than the installed one.

    False for a library that is not installed, without a catalogue row, or
    whose versions do not parse.
    """
    if not info.installed or catalog_row is None or not catalog_row.version or not info.row.version:
        return False
    try:
        from packaging.version import Version

        return Version(catalog_row.version) > Version(info.row.version)
    except Exception:
        # An unparseable version only hides the update.
        logger.debug("comparing installed and catalog versions failed", exc_info=True)
        return False


def library_verbs(
    info: LibraryInfo,
    manager: LibraryManager,
    origin: LibraryOrigin | None,
    catalog_row: Haybale | None,
) -> dict[str, Verb]:
    """The verbs offered for *info*, keyed by the verb constants (``ENABLE``, ``UPDATE``, …).

    A verb that does not apply is absent: an installed library has no
    ``INSTALL``, a protected one no ``UNINSTALL`` or ``UPDATE``. A verb that
    applies but is blocked now is present with ``allowed=False`` and the reason.

    The rules:

    - disable: blocked for a protected library, then while an enabled library depends on it;
    - enable: blocked while a dependency is missing or disabled;
    - uninstall: not offered for a protected library, blocked while any library depends on it;
    - update: offered when *catalog_row* is newer than the installed version, unless protected;
    - install: blocked while a dependency is missing or disabled, then on another OS.

    Args:
        info: The library, installed or only catalogued.
        manager: Answers the dependency questions.
        origin: The installed library's origin; ignored when *info* is not installed.
        catalog_row: The catalogue's row for an installed library (the update
            check); ignored when *info* is not installed.

    Example::

        verbs = library_verbs(info, manager, origin, catalog_row)
        if verbs.get(DISABLE, Verb(False)).allowed:
            disable_library(info.identity.name, manager, context)
    """
    if not info.installed:
        name = info.row.label or info.row.name
        missing = manager.get_missing_dependencies_for_package(info.row, require_enabled=True)
        if missing:
            names = ", ".join(f'"{d}"' for d in missing)
            return {
                INSTALL: _blocked(
                    f'"{name}" cannot be installed — {names} must be installed and enabled first.'
                )
            }
        os_reason = should_block_install_for_os(info.row)
        return {INSTALL: _blocked(os_reason) if os_reason else _ALLOWED}

    lib_id = info.identity.name
    label = info.identity.label
    protected = origin is not None and origin.is_protected
    verbs: dict[str, Verb] = {}

    if info.enabled:
        if protected:
            assert origin is not None  # protected implies an origin
            verbs[DISABLE] = _blocked(
                f'"{label}" cannot be disabled — it is {origin.value.replace("_", " ")}.'
            )
        else:
            enabled_dependents = [d for d in manager.get_installed_dependents(lib_id) if d.enabled]
            if enabled_dependents:
                names = ", ".join(f'"{d.identity.label}"' for d in enabled_dependents)
                verbs[DISABLE] = _blocked(
                    f'"{label}" cannot be disabled — {names} depend on it. Disable all dependents first.'
                )
            else:
                verbs[DISABLE] = _ALLOWED
    else:
        missing = manager.get_missing_dependencies(lib_id, require_enabled=True)
        if missing:
            names = ", ".join(f'"{d}"' for d in missing)
            verbs[ENABLE] = _blocked(f'"{label}" cannot be enabled — {names} must be enabled first.')
        else:
            verbs[ENABLE] = _ALLOWED

    if not protected:
        dependents = manager.get_installed_dependents(lib_id)
        if dependents:
            names = ", ".join(f'"{d.identity.label}"' for d in dependents)
            verbs[UNINSTALL] = _blocked(
                f'"{label}" cannot be uninstalled — {names} depend on it. Uninstall all dependents first.'
            )
        else:
            verbs[UNINSTALL] = _ALLOWED
        if update_available(info, catalog_row):
            verbs[UPDATE] = _ALLOWED

    return verbs
