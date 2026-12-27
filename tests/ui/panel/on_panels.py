"""Panels drawn on a page as a host draws them, and registered as a library registers them (CS-V2, V3).

A panel here is a real ``@panel`` class. What it draws carries a ``data-panel`` prop naming it, so a
test reads which panels a host drew, and in which order, off the page (``drawn``); a panel's
``draw_disabled()`` marks its name ``<name>:disabled``.

A registry is filled the way a library fills it: the panels' modules are files in a folder of a
package under ``tmp_path``, and ``PanelRegistry.add_folder`` scans the folder (``PanelLibrary``,
through the ``panel_library`` fixture of the folder's ``conftest.py``). Each module's source starts
with ``LIBRARY_PRELUDE``, so it can declare surfaces with ids of its own (``surface_id``) and
mark what its panels draw (``mark``).

    lib = panel_library({"menu": LIBRARY_PRELUDE + '''
        class Menu(Surface):
            id = surface_id("menu")

        @panel(surface=Menu, label="A")
        class A(BasePanel):
            def draw(self, ctx, layout):
                with layout:
                    mark("A")
    '''})
    menu = lib.module("menu").Menu
"""

from __future__ import annotations

import sys
import textwrap
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
from nicegui import ui

from haywire.core.access import AccessTier
from haywire.core.library.identity import LibraryIdentity
from haywire.ui.panel import BasePanel, PanelRegistry, panel
from haywire.ui.surface import Surface

# =============================================================================
# What a panel draws
# =============================================================================


def mark(name: str) -> ui.label:
    """Draw an element naming the panel ``name``, for ``drawn`` to read."""
    return ui.label(name).props(f"data-panel={name}")


def drawn(box: ui.element) -> list[str]:
    """The ``data-panel`` names drawn inside ``box``, in page order."""
    return [str(el.props["data-panel"]) for el in box.descendants() if "data-panel" in el.props]


class ProbeSurface(Surface):
    """The surface the probe panels of this folder's tests sit on."""

    id = "tests_ui_panel_probe_surface"


def probe_panel(
    name: str,
    *,
    requires: AccessTier | None = None,
    poll: bool | Exception = True,
    order: int = 100,
    disabled_draw: bool = False,
    on_draw: Callable[[BasePanel, Any], None] | None = None,
    polled: list[str] | None = None,
) -> type[BasePanel]:
    """A ``@panel`` on ``ProbeSurface`` that marks its name when it draws.

    ``poll`` is what its ``poll()`` returns, or raises when it is an exception; ``polled``, when
    given, records the name each time ``poll()`` runs. ``disabled_draw`` gives it a
    ``draw_disabled()`` that marks ``<name>:disabled``. ``on_draw(panel, ctx)`` runs inside its
    ``draw()``, after the mark. ``requires=None`` leaves the decorator's default.
    """
    kwargs: dict[str, Any] = {"surface": ProbeSurface, "label": name, "order": order, "registry_id": name}
    if requires is not None:
        kwargs["requires"] = requires

    def _poll(cls: Any, ctx: Any) -> bool:
        if polled is not None:
            polled.append(name)
        if isinstance(poll, Exception):
            raise poll
        return poll

    def _draw(self: BasePanel, ctx: Any, layout: Any) -> None:
        with layout:
            mark(name)
        if on_draw is not None:
            on_draw(self, ctx)

    def _draw_disabled(self: BasePanel, ctx: Any, layout: Any) -> None:
        with layout:
            mark(f"{name}:disabled")

    namespace: dict[str, Any] = {"poll": classmethod(_poll), "draw": _draw}
    if disabled_draw:
        namespace["draw_disabled"] = _draw_disabled
    cls = type(name, (BasePanel,), namespace)
    return panel(**kwargs)(cls)


# =============================================================================
# A library of panels, scanned from its folder
# =============================================================================

LIBRARY_PRELUDE = '''\
from typing import Protocol, runtime_checkable

from nicegui import ui

from haywire.core.access import AccessTier
from haywire.core.signals import Signal
from haywire.ui import elements as hui
from haywire.ui.panel import BasePanel, panel
from haywire.ui.surface import Surface
from tests.ui.panel.on_panels import mark


def surface_id(name):
    """An id no other library's surface has: this module's name and ``name``."""
    return f"{__name__}:{name}"
'''


@dataclass
class PanelLibrary:
    """A library's panels in a ``PanelRegistry``, scanned from the modules of its ``panels`` folder."""

    registry: PanelRegistry
    identity: LibraryIdentity
    folder: Path  # the ``panels`` folder

    def module(self, name: str) -> ModuleType:
        """The imported module of the folder's file ``<name>.py``."""
        return sys.modules[f"{self.identity.module_name}.panels.{name}"]

    def panel(self, module: str, name: str) -> type[BasePanel]:
        """The registered class ``name`` of the folder's module ``module``."""
        cls: type[BasePanel] = getattr(self.module(module), name)
        assert self.registry.get(cls.class_identity.registry_key) is cls, f"{name} is not registered"
        return cls


def write_panel_library(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    modules: dict[str, str],
    registry: PanelRegistry | None = None,
) -> PanelLibrary:
    """Write ``modules`` (file stem to source) as a library's ``panels`` folder under ``root``; scan it.

    The package has a name of its own, so its modules never meet another test's in ``sys.modules``;
    ``drop_panel_libraries`` forgets them after the test.
    """
    package = f"haybale_paneltest_{uuid.uuid4().hex[:12]}"
    folder = root / package / "panels"
    folder.mkdir(parents=True)
    (root / package / "__init__.py").write_text("")
    (folder / "__init__.py").write_text("")
    for stem, source in modules.items():
        (folder / f"{stem}.py").write_text(textwrap.dedent(source))
    monkeypatch.syspath_prepend(str(root))
    identity = LibraryIdentity(
        name=package, label=package, folder_path=str(root / package), module_name=package
    )
    registry = registry if registry is not None else PanelRegistry()
    registry.add_folder(str(folder), identity)
    return PanelLibrary(registry=registry, identity=identity, folder=folder)


def drop_panel_libraries(*libraries: PanelLibrary) -> None:
    """Forget the modules of ``libraries``, or of every library ``write_panel_library`` wrote."""
    prefixes = tuple(lib.identity.module_name for lib in libraries) or ("haybale_paneltest_",)
    # A copy first: another thread may import while this loops (.insights/project_sys_modules_copy.md).
    for name in [m for m in list(sys.modules) if m.startswith(prefixes)]:
        del sys.modules[name]
