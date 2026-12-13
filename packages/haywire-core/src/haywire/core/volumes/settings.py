"""Where the Examples volume is: a setting per project, or for every project."""

from __future__ import annotations

from pathlib import Path

from haywire.barn.builtin.types import STRING
from haywire.core.di.context import get_settings_registry
from haywire.core.settings import setting
from haywire.core.settings.persistence import SettingsFileStore
from haywire.core.settings.settings_framework import FrameworkSettings

__all__ = ["EXAMPLES_LOCATION_KEY", "VolumeSettings", "examples_location"]

EXAMPLES_LOCATION_KEY = "volumes.examples_location"
"""The settings key of :attr:`VolumeSettings.examples_location`."""


class VolumeSettings(FrameworkSettings, namespace="volumes"):
    """Where the built-in volumes are on this machine.

    Set the Examples location in the project's settings to move that project's Examples
    volume, or in `~/.haywire/settings.json` to give every project one examples folder.
    Empty means the project's `examples` folder; a relative path starts at the project folder.

    ```python
    VolumeSettings().examples_location = "/Users/me/haywire-examples"
    ```
    """

    examples_location = setting[STRING](
        "",
        label="Examples Location",
        description=(
            "The folder of the Examples volume, which holds one folder of examples per library. "
            "Empty: the project's examples folder. A relative path starts at the project folder."
        ),
        category="volumes",
    )


def examples_location(project_root: Path) -> Path:
    """Return where the Examples volume is for the project at *project_root*; never creates it.

    The value of :attr:`VolumeSettings.examples_location`: empty means
    ``<project_root>/examples``, a relative path starts at *project_root*, and ``~`` is
    expanded. With no settings registry in the process (a command-line tool), the value
    is read from the project's ``.haywire/settings.json``, then ``~/.haywire/settings.json``.
    """
    raw = _setting_value(project_root).strip()
    if not raw:
        return project_root / "examples"
    location = Path(raw).expanduser()
    return location if location.is_absolute() else project_root / location


def _setting_value(project_root: Path) -> str:
    try:
        registry = get_settings_registry()
    except RuntimeError:
        registry = None  # A command-line tool: no studio, no registry; the files say it.
    if registry is not None and registry.has_definition(EXAMPLES_LOCATION_KEY):
        value, _source = registry.resolve(EXAMPLES_LOCATION_KEY)
        return value if isinstance(value, str) else ""
    store = SettingsFileStore()
    for path in (project_root / ".haywire" / "settings.json", Path.home() / ".haywire" / "settings.json"):
        if not path.is_file():
            continue
        entry = (store.read(path) or {}).get(EXAMPLES_LOCATION_KEY)
        value = entry.get("value") if isinstance(entry, dict) else entry
        if isinstance(value, str) and value.strip():
            return value
    return ""
