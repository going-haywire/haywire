"""A settings row's Develop flyout opens the code behind the row, in developer mode only.

The expected behaviour is ``SessionContext.developer_mode``'s comment and ``render_utils``'s
*Developer submenu* section: in developer mode a row's menu ends with Develop, whose entries are the
settings source (the bag's class, or for a node's bag the node's) and the panel source (the panel
drawing the row), each only when its key resolves. Each entry opens the code in the context slot
(``RevealComponentSource``) or the file in the code editor (``RevealSource``); a key resolving to no
file opens nothing. Core publishes the signal and never names an editor: a barn library answers.

The form is drawn on a page for a real session, outside any panel or by a ``@panel`` through
``render_panel`` as a host draws one; a test clicks the entries and hears what the session publishes.
"""

from __future__ import annotations

import inspect
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from nicegui import ui
from nicegui.testing import User

from haybale_testing.nodes.testbed.settings_probe import SettingsProbeNode
from haywire.barn.builtin.types import FLOAT
from haywire.core.access import AccessTier
from haywire.core.debug.debug_settings import DebugSettings
from haywire.core.settings import Settings, setting
from haywire.core.signals import RevealComponentSource, RevealSource
from haywire.ui.elements.flyout import FlyoutMenu
from haywire.ui.panel import BasePanel, panel
from haywire.ui.panel.host_rendering import render_panel
from haywire.ui.panel.layout import PanelLayout
from haywire.ui.panel.render_utils import render_schema, render_settings
from haywire.ui.surface import Surface
from tests.conftest import make_node
from tests.ui.panel.on_form import DevelopEntry, Form, develop_entries, draw_form, row_menu
from tests.ui.user_wait import eventually
from tests.ui.widget.on_page import click, send

pytestmark = [pytest.mark.integration, pytest.mark.anyio]


class _DevelopSurface(Surface):
    id = "developer_row_menu_test_surface"


@pytest.fixture
def probe(graph_with_library_system: Any) -> Any:
    """A ``SettingsProbeNode`` in a graph: its bag has no identity, its node has."""
    return make_node(graph_with_library_system, SettingsProbeNode.class_identity.registry_key).node


@pytest.fixture
def heard(ctx: Any) -> list[Any]:
    """What the session publishes for a source to open, in order."""
    signals: list[Any] = []
    for kind in (RevealComponentSource, RevealSource):
        ctx.session.subscribe(kind, signals.append)
    return signals


def _settings_panel(draw_form_of: Callable[[Any], object]) -> type[BasePanel]:
    """A panel that draws what ``draw_form_of(ctx)`` draws, as a properties panel draws settings."""

    @panel(surface=_DevelopSurface, label="Probe Settings", registry_id="developer_row_menu_test_panel")
    class _ProbeSettingsPanel(BasePanel):
        def draw(self, ctx: Any, layout: PanelLayout) -> None:
            with layout:
                draw_form_of(ctx)

    return _ProbeSettingsPanel


async def _form(user: User, ctx: Any, bag: Any, *, developer: bool = True) -> Form:
    """Draw ``bag``'s form outside any panel, in developer mode or not."""
    ctx.developer_mode = developer
    return await draw_form(user, lambda: render_settings(ctx, bag, route=None))


async def _in_panel(
    user: User, ctx: Any, bag: Any = None, *, draw_form_of: Callable[[Any], object] | None = None
) -> tuple[Form, type[BasePanel]]:
    """Draw ``bag``'s form (or what ``draw_form_of`` draws) by a panel, in developer mode."""
    ctx.developer_mode = True
    panel_cls = _settings_panel(draw_form_of or (lambda c: render_settings(c, bag, route=None)))
    form = await draw_form(user, lambda: render_panel(panel_cls, ctx, PanelLayout(ui.column())))
    return form, panel_cls


def _key(cls: Any) -> str:
    return str(cls.class_identity.registry_key)


# =============================================================================
# Developer mode
# =============================================================================


async def test_out_of_developer_mode_a_row_offers_no_develop_entry(user, ctx, probe):
    form = await _form(user, ctx, probe.example, developer=False)

    assert row_menu(form.row("persistent_value")).develop is None


async def test_developer_mode_adds_develop_last_and_changes_nothing_else(user, ctx, probe):
    plain = row_menu((await _form(user, ctx, probe.example, developer=False)).row("persistent_value"))
    developing = row_menu((await _form(user, ctx, probe.example)).row("persistent_value"))

    assert developing.entries() == [*plain.entries(), "develop"]


@pytest.mark.parametrize(("held", "offered"), [(AccessTier.EDIT, False), (AccessTier.ADMIN, True)])
async def test_develop_is_offered_from_admin_on(user, ctx, probe, tier, held, offered):
    """Each entry opens the Component Source editor or the Code Editor, which need admin (#657)."""
    tier(held)
    form = await _form(user, ctx, probe.example)

    assert (row_menu(form.row("persistent_value")).develop is not None) is offered


async def test_a_bag_whose_code_resolves_nowhere_offers_no_develop_entry(user, ctx):
    """A bag of no registered class, drawn outside a panel: an empty flyout would be a dead entry."""

    class Orphan(Settings):
        value = setting[FLOAT](0.5)

    form = await _form(user, ctx, Orphan())

    assert row_menu(form.row("value")).develop is None


# =============================================================================
# Where the code is
# =============================================================================


async def test_a_nodes_bag_opens_its_nodes_source_in_the_context_slot(user, ctx, probe, heard):
    """A node's bag is never registered: its code is the node's, whose file declares the bag."""
    form = await _form(user, ctx, probe.example)
    (settings_source,) = develop_entries(row_menu(form.row("persistent_value")))

    click(user, settings_source.in_context)

    assert heard == [RevealComponentSource(registry_key=_key(SettingsProbeNode))]


async def test_a_nodes_bag_opens_its_nodes_file_in_the_code_editor(user, ctx, probe, heard):
    form = await _form(user, ctx, probe.example)
    (settings_source,) = develop_entries(row_menu(form.row("persistent_value")))

    click(user, settings_source.in_code_editor)

    path = Path(inspect.getfile(SettingsProbeNode))
    assert heard == [RevealSource(binding_id=str(path), label=path.name)]


async def test_a_registered_settings_schema_opens_its_own_source(user, ctx, library_system, heard):
    """A registry row has no bag: its code is the class that declared the field."""
    ctx.developer_mode = True
    registry = library_system.get_settings_registry()
    form = await draw_form(user, lambda: render_schema(ctx, DebugSettings, registry))
    first = next(name for kind, name in form.layout() if kind == "field")
    (settings_source,) = develop_entries(row_menu(form.row(first)))

    click(user, settings_source.in_context)

    assert heard == [RevealComponentSource(registry_key=_key(DebugSettings))]


async def test_a_row_a_panel_draws_also_opens_the_panels_source(user, ctx, probe, heard):
    form, panel_cls = await _in_panel(user, ctx, probe.example)
    settings_source, panel_source = develop_entries(row_menu(form.row("persistent_value")))

    click(user, panel_source.in_context)

    assert heard == [RevealComponentSource(registry_key=_key(panel_cls))]


async def test_a_registry_row_a_panel_draws_also_opens_the_panels_source(user, ctx, library_system, heard):
    registry = library_system.get_settings_registry()
    form, panel_cls = await _in_panel(
        user, ctx, draw_form_of=lambda c: render_schema(c, DebugSettings, registry)
    )
    first = next(name for kind, name in form.layout() if kind == "field")
    _settings_source, panel_source = develop_entries(row_menu(form.row(first)))

    click(user, panel_source.in_context)

    assert heard == [RevealComponentSource(registry_key=_key(panel_cls))]


async def test_a_key_resolving_to_no_file_opens_nothing_in_the_code_editor(user, ctx, probe, heard):
    """The test's panel is registered nowhere, so no file is found for its key."""
    form, _panel_cls = await _in_panel(user, ctx, probe.example)
    _settings_source, panel_source = develop_entries(row_menu(form.row("persistent_value")))

    click(user, panel_source.in_code_editor)

    assert heard == []


# =============================================================================
# How the flyout looks and behaves (each shipped broken once and was caught in the browser)
# =============================================================================


def _opened(entry: DevelopEntry) -> bool:
    (body,) = [c for c in entry.anchor.default_slot.children if isinstance(c, FlyoutMenu)]
    return bool(body.value)


async def test_opening_one_develop_entry_closes_the_other(user, ctx, probe):
    """The two entries share one sibling group: a hover opens one and closes the other's flyout."""
    form, _panel_cls = await _in_panel(user, ctx, probe.example)
    first, second = develop_entries(row_menu(form.row("persistent_value")))

    send(user, first.anchor, "mouseenter")
    assert await eventually(lambda: _opened(first))
    send(user, second.anchor, "mouseenter")

    assert await eventually(lambda: _opened(second))
    assert not _opened(first)


async def test_the_develop_entry_is_live_and_as_dense_as_its_siblings(user, ctx, probe):
    """Drawn as a submenu row it greyed itself and sat shorter than Reset and Promote."""
    menu = row_menu((await _form(user, ctx, probe.example)).row("persistent_value"))
    assert menu.develop is not None

    assert "hw-disabled" not in menu.develop.classes
    assert menu.develop.props.get("dense") == menu.reset.props.get("dense")


async def test_the_develop_entries_do_not_wrap(user, ctx, probe):
    """Quasar flips a flyout leftward near the panel's edge and shrinks it, wrapping the longest label."""
    form, _panel_cls = await _in_panel(user, ctx, probe.example)
    entries = develop_entries(row_menu(form.row("persistent_value")))

    leaves = [item for entry in entries for item in (entry.anchor, entry.in_context, entry.in_code_editor)]
    assert leaves
    assert all(leaf.style.get("white-space") == "nowrap" for leaf in leaves)


# =============================================================================
# The dependency boundary
# =============================================================================


def test_render_utils_does_not_import_any_barn_library():
    """Core knows a registry key but never an editor: naming one imports a barn library, the arrow backwards.

    ``.insights/project_app_library_dependency_direction.md``; a ``try: import haybale_studio`` is the
    same edge, silently.
    """
    from haywire.ui.panel import render_utils

    # Scans the module for barn-library names: a layering invariant.
    source = inspect.getsource(render_utils)  # noqa: TID251
    offenders = [
        line
        for line in source.splitlines()
        if line.lstrip().startswith(("import haybale_", "from haybale_"))
    ]
    assert offenders == [], f"core must not import a barn library: {offenders}"
