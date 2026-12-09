"""Diagnostics: how much Device In's and Device Out's status, and the Audio Devices editor, say.

While everything works the numbers (latency, dropouts, the device's period) tell the user
nothing; when something goes wrong they say what. ``Diagnostics`` picks: the state alone, the
numbers while something is wrong, or the numbers always. Audio settings hold it, and a node can
set its own. The device badge shows every dropout cause at each level.
"""

from __future__ import annotations

from enum import StrEnum


class Diagnostics(StrEnum):
    """How much a status says: ``QUIET``, ``WARNINGS`` (the default) or ``VERBOSE``.

    Saved as its value, so a level added later renumbers nothing; a value no longer defined reads
    as ``WARNINGS`` (``coerce``).
    """

    QUIET = "quiet"
    WARNINGS = "warnings"
    VERBOSE = "verbose"

    @property
    def label(self) -> str:
        """The text of the setting's menu."""
        return _LABELS[self]

    def shows(self, trouble: bool) -> bool:
        """Whether a status shows its numbers: verbose always, warnings during ``trouble``, quiet never."""
        return self is Diagnostics.VERBOSE or (trouble and self is Diagnostics.WARNINGS)

    @classmethod
    def coerce(cls, value: object) -> Diagnostics:
        """Return the level ``value`` saves; ``WARNINGS`` for anything else, never raising."""
        if isinstance(value, cls):
            return value
        try:
            return cls(str(value))
        except ValueError:
            return cls.WARNINGS


_LABELS: dict[Diagnostics, str] = {
    Diagnostics.QUIET: "Quiet: the state alone",
    Diagnostics.WARNINGS: "Warnings: the numbers when something is wrong",
    Diagnostics.VERBOSE: "Verbose: the numbers always",
}


def diagnostics_options() -> dict[str, str]:
    """The Diagnostics menu: each level's saved value and its text."""
    return {level.value: level.label for level in Diagnostics}
