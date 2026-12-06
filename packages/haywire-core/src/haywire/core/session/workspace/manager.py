# packages/haywire-core/src/haywire/core/session/workspace/manager.py
"""WorkspaceManager — dumb JSON persistence for the workspace snapshot.

Holds a raw ``snapshot`` dict. Knows nothing about slots, editors, or
OpenBehavior. Slots are responsible for interpreting and producing snapshots.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from haywire.core.storage import HAYWIRE_DIR, ensure_haywire_dir

logger = logging.getLogger(__name__)

_STATE_FILENAME = "workspace_state.json"


class WorkspaceManager:
    """Loads and saves the workspace snapshot dict to/from disk.

    The snapshot is a plain dict with one key per slot name. The structure
    of each slot sub-dict is defined and interpreted by the slot classes —
    WorkspaceManager is intentionally unaware of it, and keeps any other key
    an older file holds (a ``"haystack"`` key) as it is.

    One instance per studio, shared by every session: a page builds its
    layout from :attr:`snapshot`, and the file changes only through
    :meth:`save`, which the studio calls when a user saves the layout.

    Attributes:
        snapshot: The raw dict loaded from disk, or ``{}`` if no file exists
            or the file failed to parse. Updated by ``save()``.
    """

    def __init__(self, project_path: Path):
        self._project_path = project_path
        self.snapshot: dict = self._load()

    def _load(self) -> dict:
        """Read the snapshot from disk. Returns ``{}`` on missing or corrupt file."""
        state_file = self._project_path / HAYWIRE_DIR / _STATE_FILENAME
        if not state_file.exists():
            return {}
        try:
            return json.loads(state_file.read_text())
        except Exception as e:
            logger.warning(f"WorkspaceManager: failed to load {state_file}: {e}. Starting fresh.")
            return {}

    def save(self, snapshot: dict) -> None:
        """Persist ``snapshot`` to disk and update ``self.snapshot``."""
        state_file = ensure_haywire_dir(self._project_path / HAYWIRE_DIR) / _STATE_FILENAME
        state_file.write_text(json.dumps(snapshot, indent=2))
        self.snapshot = snapshot
        logger.info(f"WorkspaceManager: saved snapshot to {state_file}")
