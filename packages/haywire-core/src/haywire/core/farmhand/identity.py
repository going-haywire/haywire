"""Class identity for Farmhand (MCP tool) components.

Extends BaseIdentity like every sibling identity (NodeIdentity, EditorIdentity,
LibraryStateClassIdentity).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from haywire.core.access import AccessTier
from haywire.core.registry.identity import BaseIdentity


@dataclass
class ToolAnnotations:
    """SDK-free mirror of the MCP spec's tool annotations (consent hints)."""

    read_only_hint: bool = False
    destructive_hint: bool = False
    idempotent_hint: bool = False
    open_world_hint: bool = False

    def to_dict(self) -> dict:
        """Return the hints under their MCP names (``readOnlyHint``, ``destructiveHint``, …)."""
        return {
            "readOnlyHint": self.read_only_hint,
            "destructiveHint": self.destructive_hint,
            "idempotentHint": self.idempotent_hint,
            "openWorldHint": self.open_world_hint,
        }


@dataclass
class FarmhandIdentity(BaseIdentity):
    """Farmhand identity: BaseIdentity plus MCP consent annotations and agent-facing instructions.

    Inherits registry_id/registry_key/label/description/deprecation_warning/
    hidden/class_name/module from BaseIdentity; adds MCP consent annotations
    and agent-facing instructions.

        description (inherited): short human-facing blurb (docs, catalog).

        instructions: required, sent verbatim as MCP ``Tool.description`` —
            see ``@farmhand`` decorator docstring for authoring guidance.
            ``kw_only`` needed since BaseIdentity's fields all have defaults and
            ``instructions`` doesn't; decorator only ever constructs via kwargs.
        requires: Minimum AccessTier needed to list and call this tool,
            defaulting to AccessTier.EDIT
    """

    annotations: ToolAnnotations = field(default_factory=ToolAnnotations)
    requires: AccessTier = AccessTier.EDIT
    instructions: str = field(kw_only=True)
