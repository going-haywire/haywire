"""Volume keys: ``<library-id>:volume:<name>``, the identity a graph stores for a volume."""

from __future__ import annotations

import re

__all__ = [
    "BUILT_IN_KEYS",
    "EXAMPLES_KEY",
    "PROJECT_KEY",
    "VOLUME_KEY_RE",
    "is_user_volume_key",
    "user_volume_key",
    "volume_name",
    "volume_owner",
]

VOLUME_KEY_RE = re.compile(r"^[a-z][a-z0-9-]*:volume:[a-z][a-z0-9_-]*$")
_NAME_RE = re.compile(r"^[a-z][a-z0-9_-]*$")

PROJECT_KEY = "haywire-core:volume:project"
"""The built-in volume at the open project's folder."""

EXAMPLES_KEY = "haywire-core:volume:examples"
"""The built-in volume that holds one folder of examples per library (``<haybale-name>/``): the
open project's ``examples`` folder, or the folder ``VolumeSettings.examples_location`` names."""

BUILT_IN_KEYS = (PROJECT_KEY, EXAMPLES_KEY)
"""The volumes every project has: never stored in the volumes file, never changed in the Volumes editor."""


def user_volume_key(name: str) -> str:
    """Return the key of a volume a user adds, ``user:volume:<name>``.

    Raises:
        ValueError: If *name* is not lowercase letters, digits, ``-`` or ``_``,
            starting with a letter.
    """
    if not _NAME_RE.match(name):
        raise ValueError(
            f"Invalid volume name {name!r}: use lowercase letters, digits, '-' or '_',"
            " starting with a letter"
        )
    return f"user:volume:{name}"


def is_user_volume_key(key: str) -> bool:
    """Return whether *key* names a volume a user added (``user:volume:<name>``), not a library's."""
    return key.startswith("user:volume:")


def volume_name(key: str) -> str:
    """Return the name part of *key* (``models`` for ``haybale-models:volume:models``)."""
    return key.rsplit(":", 1)[-1]


def volume_owner(key: str) -> str:
    """Return the owner part of *key*: the library id, ``user`` or ``haywire-core``.

    ``haybale-models`` for ``haybale-models:volume:models``, ``user`` for a volume a user
    added, ``haywire-core`` for the project volume.
    """
    return key.split(":", 1)[0]
