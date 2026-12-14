"""Surfaces declared by the studio library.

One file per surface, holding the surface and the Protocol it names in
``provides`` — a convention, not machinery.
"""

from __future__ import annotations

from haybale_studio.surfaces.file import FileActions, FileMenu
from haybale_studio.surfaces.graph_file import GraphFileMenu

__all__ = ["FileActions", "FileMenu", "GraphFileMenu"]
