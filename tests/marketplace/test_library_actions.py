"""``library_verbs``: which verbs a library offers, and why a blocked one is blocked."""

from __future__ import annotations

from typing import Any, cast
from unittest.mock import patch

import pytest

from haybale_marketplace.library_actions import (
    DISABLE,
    ENABLE,
    INSTALL,
    UNINSTALL,
    UPDATE,
    Verb,
    library_verbs,
)
from haybale_marketplace.library_origin import LibraryOrigin
from haywire.core.library.haybale import Haybale
from haywire.core.library.identity import LibraryIdentity
from haywire.core.library.info import LibraryInfo
from haywire.core.library.install_type import InstallType

pytestmark = pytest.mark.unit

ALLOWED = Verb(allowed=True)


def _installed(name: str = "haybale_a", *, enabled: bool = True, version: str = "1.0.0") -> LibraryInfo:
    return LibraryInfo(
        row=Haybale(name=name.replace("_", "-"), version=version, label=name.upper()),
        identity=LibraryIdentity(name=name, label=name.upper(), version=version),
        enabled=enabled,
        install_type=InstallType.EDITABLE,
    )


def _available(*, os: list[str] | None = None) -> LibraryInfo:
    return LibraryInfo(
        row=Haybale(name="haybale-new", version="1.0.0", label="New", os=os or []),
        identity=LibraryIdentity(),
        enabled=False,
        install_type=InstallType.NOT_INSTALLED,
    )


class _Manager:
    """Answers the dependency questions with fixed lists."""

    def __init__(
        self,
        *,
        dependents: list[LibraryInfo] | None = None,
        missing: list[str] | None = None,
    ) -> None:
        self._dependents = dependents or []
        self._missing = missing or []

    def get_installed_dependents(self, library_id: str) -> list[LibraryInfo]:
        return self._dependents

    def get_missing_dependencies(self, library_id: str, require_enabled: bool) -> list[str]:
        return self._missing

    def get_missing_dependencies_for_package(self, pkg: Haybale, *, require_enabled: bool) -> list[str]:
        return self._missing


def _verbs(
    info: LibraryInfo,
    manager: _Manager | None = None,
    origin: LibraryOrigin | None = LibraryOrigin.PYPI,
    catalog_row: Haybale | None = None,
) -> dict[str, Verb]:
    return library_verbs(info, cast(Any, manager or _Manager()), origin, catalog_row)


def test_an_enabled_library_without_dependents_can_be_disabled_and_uninstalled() -> None:
    assert _verbs(_installed()) == {DISABLE: ALLOWED, UNINSTALL: ALLOWED}


@pytest.mark.parametrize("origin", [LibraryOrigin.FRAMEWORK, LibraryOrigin.PROJECT_LOCAL])
def test_a_protected_library_cannot_be_disabled_nor_uninstalled(origin: LibraryOrigin) -> None:
    verbs = _verbs(_installed(), origin=origin)

    assert set(verbs) == {DISABLE}
    assert not verbs[DISABLE].allowed
    assert (
        verbs[DISABLE].block_reason
        == f'"HAYBALE_A" cannot be disabled — it is {origin.value.replace("_", " ")}.'
    )


def test_an_enabled_dependent_blocks_disable() -> None:
    manager = _Manager(dependents=[_installed("haybale_b", enabled=True)])

    verbs = _verbs(_installed(), manager)

    assert verbs[DISABLE] == Verb(
        False, '"HAYBALE_A" cannot be disabled — "HAYBALE_B" depend on it. Disable all dependents first.'
    )


def test_any_dependent_blocks_uninstall_but_only_an_enabled_one_blocks_disable() -> None:
    manager = _Manager(dependents=[_installed("haybale_b", enabled=False)])

    verbs = _verbs(_installed(), manager)

    assert verbs[DISABLE] == ALLOWED
    assert verbs[UNINSTALL] == Verb(
        False,
        '"HAYBALE_A" cannot be uninstalled — "HAYBALE_B" depend on it. Uninstall all dependents first.',
    )


def test_a_disabled_dependency_blocks_enable() -> None:
    verbs = _verbs(_installed(enabled=False), _Manager(missing=["haybale_dep"]))

    assert verbs[ENABLE] == Verb(
        False, '"HAYBALE_A" cannot be enabled — "haybale_dep" must be enabled first.'
    )


def test_a_disabled_library_with_its_dependencies_can_be_enabled() -> None:
    assert _verbs(_installed(enabled=False)) == {ENABLE: ALLOWED, UNINSTALL: ALLOWED}


def test_a_missing_dependency_blocks_install() -> None:
    verbs = _verbs(_available(), _Manager(missing=["haybale_dep"]), origin=None)

    assert verbs == {
        INSTALL: Verb(
            False, '"New" cannot be installed — "haybale_dep" must be installed and enabled first.'
        )
    }


def test_another_os_blocks_install() -> None:
    with patch("haywire.core.marketstall.haybale_supports_current_os", return_value=False):
        verbs = _verbs(_available(os=["linux"]), origin=None)

    assert verbs == {INSTALL: Verb(False, "Not available on this OS; this library targets: linux.")}


def test_an_available_library_can_be_installed() -> None:
    assert _verbs(_available(), origin=None) == {INSTALL: ALLOWED}


@pytest.mark.parametrize(
    ("catalog_version", "offered"),
    [("2.0.0", True), ("1.0.0", False), ("0.9.0", False), ("not-a-version", False)],
)
def test_update_is_offered_only_for_a_newer_catalogue_version(catalog_version: str, offered: bool) -> None:
    row = Haybale(name="haybale-a", version=catalog_version)

    assert (UPDATE in _verbs(_installed(), catalog_row=row)) is offered


def test_a_protected_library_offers_no_update() -> None:
    row = Haybale(name="haybale-a", version="2.0.0")

    assert UPDATE not in _verbs(_installed(), origin=LibraryOrigin.FRAMEWORK, catalog_row=row)
