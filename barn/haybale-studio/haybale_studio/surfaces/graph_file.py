"""The graph-file menu: what can be done with a graph, for a ``.haywire`` file.

Its panels act on the graph, not on the file: haybale-haystack's *Load into Haystack* is
one. It shows in two places:

- **The file browser's menu** (``FileMenu``) hosts it above the file's own entries,
  through ``GraphFileSectionPanel``.
- **A list of graphs outside the file browser** opens it on its own, through
  ``SessionFileMenuProvider.on_graph_context``. The examples of Component Detail and of the
  Library Detail do: what the file browser offers for a file (an editor, and so on) is
  not theirs to offer.

A library adds a graph action once, here, and it shows in both. Its panels read the graph
from ``FileBrowserState.right_clicked_file``, as the file menu's panels do, and may ask
their host for the file menu's verbs (``FileActions``).
"""

from __future__ import annotations

from typing import Any, ClassVar

from haybale_studio.surfaces.file import FileActions
from haywire.api.workbench import Surface

_GRAPH_SUFFIX = ".haywire"


class GraphFileMenu(Surface):
    """What can be done with a graph file, in the file browser's menu and on its own."""

    id: ClassVar[str] = "graph-file"
    provides = FileActions

    @classmethod
    def poll(cls, ctx: Any) -> bool:
        """Whether the file the menu is open on is a graph."""
        from haybale_studio.states.file_browser_state import FileBrowserState

        try:
            file = ctx.data[FileBrowserState].right_clicked_file
        except KeyError:
            return False
        return file is not None and file.suffix.lower() == _GRAPH_SUFFIX
