"""Farmhand — one class per MCP tool, contributed from a library's farmhands/ folder."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, ClassVar

from haywire.core.farmhand.schema import derive_input_schema

if TYPE_CHECKING:
    from haywire.core.farmhand.context import FarmhandContext
    from haywire.core.farmhand.identity import FarmhandIdentity
    from haywire.core.library.identity import LibraryIdentity


class Farmhand:
    """Base class for MCP tools.

    Subclass, decorate with @farmhand, implement one async run(ctx, ...).
    The input schema derives from run()'s signature (type hints + defaults);
    set input_schema_override for constraints hints can't express.
    """

    class_identity: ClassVar[FarmhandIdentity]
    class_library: ClassVar[LibraryIdentity]
    input_schema_override: ClassVar[dict | None] = None

    async def run(self, ctx: FarmhandContext, *args: Any, **kwargs: Any) -> dict:
        """Do the tool's work and return its result; implement it in a subclass.

        The tool's parameters are this method's own keyword parameters, after ``ctx``; their
        type hints and defaults become the input schema (see ``input_schema``). It must be
        ``async``: ``@farmhand`` raises ``TypeError`` at class-definition time otherwise,
        because the tool runs on the studio's own event loop.

        Args:
            ctx: The facade for this call: state, registries, broadcasts, offloading and progress.

        Returns:
            The result the agent receives, as JSON-compatible data. The host adds
            ``summary: "<tool name>: ok"`` to a dict that has no ``summary``, and sends the
            result both as text and as structured content from one ``json.dumps(result,
            default=str)``: a value JSON cannot hold arrives as its ``repr``, not as an error.

        Raises:
            FarmhandError: For an expected failure (a bad argument, an id not found); the agent
                receives its code and message.
        """
        # *args/**kwargs mirror BaseNode.worker so concrete subclasses can declare
        # their own positional tool parameters without a signature-override error.
        raise NotImplementedError

    @classmethod
    def mcp_name(cls) -> str:
        """Return the tool's name over MCP: ``<library>_<registry id>``."""
        lib_id, _, registry_id = cls.class_identity.registry_key.split(":")
        return f"{lib_id}_{registry_id}"

    @classmethod
    def input_schema(cls) -> dict:
        """Return the JSON input schema: ``input_schema_override``, or else one derived from ``run``.

        The derived schema maps ``str``, ``int``, ``float``, ``bool``, ``dict`` and
        ``list[T]`` to their JSON types, ``X | None`` to the schema of ``X``, and any other
        annotation, or none, to "any JSON value". A parameter without a default is required.
        It carries no ``enum``, no bounds and no per-parameter descriptions: set
        ``input_schema_override`` for those, which replaces the derived schema whole.
        """
        if cls.input_schema_override is not None:
            return cls.input_schema_override
        return derive_input_schema(cls.run)
