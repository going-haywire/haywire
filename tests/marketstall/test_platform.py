"""current_os() — spec §2.1 mapping table."""

from __future__ import annotations

from unittest.mock import patch

import pytest


@pytest.mark.unit
def test_current_os_maps_darwin_to_macos() -> None:
    from haywire.core.marketstall import platform as marketstall_platform
    from haywire.core.marketstall.platform import current_os

    with patch.object(marketstall_platform.platform, "system", return_value="Darwin"):
        assert current_os() == "macos"


@pytest.mark.unit
def test_haybale_does_not_support_current_when_not_listed() -> None:
    from haywire.core.library.haybale import Haybale
    from haywire.core.marketstall import platform as marketstall_platform
    from haywire.core.marketstall.platform import haybale_supports_current_os

    h = Haybale(name="x", version="0.0.1", os=["macos"])
    with patch.object(marketstall_platform.platform, "system", return_value="Linux"):
        assert haybale_supports_current_os(h) is False


@pytest.mark.unit
def test_haybale_on_other_os_supported_when_empty() -> None:
    """Pure-Python library with no os declared still installs on unknown OSes."""
    from haywire.core.library.haybale import Haybale
    from haywire.core.marketstall import platform as marketstall_platform
    from haywire.core.marketstall.platform import haybale_supports_current_os

    h = Haybale(name="x", version="0.0.1", os=[])
    with patch.object(marketstall_platform.platform, "system", return_value="Haiku"):
        assert haybale_supports_current_os(h) is True
