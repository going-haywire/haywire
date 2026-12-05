"""VolumesState — per-session state for the Volumes editor.

Holds an *Add a volume* request (``RevealAddVolume``) between the editor's
``@reveal_on`` hook, which runs for the class with no instance, and the editor
instance that opens the dialog: ``draw()`` when the reveal creates the tab, the
instance's ``@react_on(VolumesState.pending_add)`` when the tab already exists.
Whichever comes first takes the request and clears it.
"""

from __future__ import annotations

from haywire.api.workbench import RevealAddVolume, SessionState, signal_field, state


@state(label="Volumes State", description="Per-session state for the Volumes editor.")
class VolumesState(SessionState):
    """Per-session state for the Volumes editor."""

    pending_add: RevealAddVolume | None = signal_field(None)
