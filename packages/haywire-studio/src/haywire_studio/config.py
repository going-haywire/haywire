"""Global and project-level configuration management for Haywire.

Global config lives at ~/.haywire/ and stores user preferences,
marketplace sources, and recently opened projects.
"""

from __future__ import annotations

import os
from pathlib import Path

import toml

DEFAULT_GLOBAL_CONFIG = {
    "haywire": {
        "version": "0.1.0",
    },
    "ui": {
        "theme": "modern",
    },
}


def _global_config_dir() -> Path:
    """Return ``~/.haywire``, under the home folder as it is now."""
    return Path.home() / ".haywire"


def ensure_global_config():
    """Create ~/.haywire/ with defaults if missing."""
    global_dir = _global_config_dir()
    global_dir.mkdir(exist_ok=True)

    config_file = global_dir / "config.toml"
    if not config_file.exists():
        config_file.write_text(toml.dumps(DEFAULT_GLOBAL_CONFIG))

    recent_file = global_dir / "recent_projects.toml"
    if not recent_file.exists():
        recent_file.write_text(toml.dumps({"projects": []}))


def get_global_config() -> dict:
    """Read ~/.haywire/config.toml."""
    ensure_global_config()
    return toml.loads((_global_config_dir() / "config.toml").read_text())


def get_recent_projects() -> list[str]:
    """Read ~/.haywire/recent_projects.toml."""
    ensure_global_config()
    data = toml.loads((_global_config_dir() / "recent_projects.toml").read_text())
    return data.get("projects", [])


def add_recent_project(project_path: str):
    """Add a project path to the recent projects list."""
    ensure_global_config()
    recent_file = _global_config_dir() / "recent_projects.toml"
    data = toml.loads(recent_file.read_text())
    projects = data.get("projects", [])

    # Normalize and deduplicate
    abs_path = os.path.abspath(project_path)
    if abs_path in projects:
        projects.remove(abs_path)
    projects.insert(0, abs_path)

    # Keep only last 20
    data["projects"] = projects[:20]
    recent_file.write_text(toml.dumps(data))
