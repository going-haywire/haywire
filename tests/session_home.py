"""A home folder of the test session's own, so no test reads or writes the real ``~/.haywire`` (#594).

``tests/conftest.py`` calls :func:`enter_session_home` before it imports anything of Haywire's.
Code reads the home when it uses a path under it, never at import, so ``Path.home()``,
``~/.haywire`` and ``library_storage_dir()`` resolve under the session's home, and a test that
moves ``HOME`` moves them for all it runs. Each pytest process, the controller and every xdist
worker, makes a home of its own: a worker never shares its files with another. A subprocess a
test starts (the browser tier's harness server, a CLI run) inherits the process's home through
the environment.

The home's marketplace file subscribes to nothing, so the marketplace state every real shell
enables fetches no feed. Two tool caches the suite needs keep their place under the real home:
Playwright's browsers, and uv's cache for the tests that run ``uv``.
"""

from __future__ import annotations

import atexit
import os
import shutil
import sys
import tempfile
from pathlib import Path

#: The file :func:`enter_session_home` writes, relative to the home.
MARKETPLACE_FILE = Path(".haywire") / "db" / "haybale_marketplace" / "marketplace.toml"

_NO_SUBSCRIPTIONS = (
    "# The test session's marketplace: no subscriptions, so no refresh fetches a feed.\n"
    "# A test that needs a feed serves one on loopback (tests/README.md, *Home and network*).\n"
)


def _cache_root(real_home: Path) -> Path:
    """Where Playwright and uv put their caches on Linux and macOS when nothing says otherwise."""
    return Path(os.environ.get("XDG_CACHE_HOME") or real_home / ".cache")


def _playwright_browsers(real_home: Path) -> Path:
    """Playwright's default folder of installed browsers, on each platform."""
    if sys.platform == "darwin":
        return real_home / "Library" / "Caches" / "ms-playwright"
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or real_home / "AppData" / "Local") / "ms-playwright"
    return _cache_root(real_home) / "ms-playwright"


def _uv_cache(real_home: Path) -> Path:
    """The default cache folder of uv, on each platform."""
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or real_home / "AppData" / "Local") / "uv" / "cache"
    return _cache_root(real_home) / "uv"


def enter_session_home() -> Path:
    """Point this process's home folder at a new empty folder, removed when the process exits.

    Sets ``HOME`` (``USERPROFILE`` on Windows), which ``Path.home()`` and ``expanduser`` read.
    Before that it pins ``PLAYWRIGHT_BROWSERS_PATH`` and ``UV_CACHE_DIR`` to their defaults under
    the real home, unless they are set already, as they are in an xdist worker, which inherits
    the controller's environment.

    Returns:
        The new home folder.
    """
    real_home = Path.home()
    os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(_playwright_browsers(real_home)))
    os.environ.setdefault("UV_CACHE_DIR", str(_uv_cache(real_home)))

    home = Path(tempfile.mkdtemp(prefix="haywire-test-home-"))
    atexit.register(shutil.rmtree, home, ignore_errors=True)
    os.environ["USERPROFILE" if sys.platform == "win32" else "HOME"] = str(home)

    marketplace = home / MARKETPLACE_FILE
    marketplace.parent.mkdir(parents=True)
    marketplace.write_text(_NO_SUBSCRIPTIONS, encoding="utf-8")
    return home
