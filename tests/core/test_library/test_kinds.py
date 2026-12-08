from __future__ import annotations

from haywire.core.library.kinds import (
    own_docstring,
)


def test_own_docstring_never_inherits():
    class Base:
        """Base prose."""

    class Documented(Base):
        """Own prose.

        More.
        """

    class Undocumented(Base):
        pass

    assert own_docstring(Documented) == "Own prose.\n\nMore."
    assert own_docstring(Undocumented) == ""
    assert own_docstring(Documented()) == ""  # a document component is an instance
