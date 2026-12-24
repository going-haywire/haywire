"""A skin can own resources that a card's cleanup releases (``BaseSkin.on_card_cleanup``).

The expected behaviour is ``on_card_cleanup``'s docstring: a callback registered from ``render``
runs when the card is redrawn or torn down, once, after the card's widgets; if the render fails,
it runs at once.

The skins are a library's, written under ``tmp_path`` and scanned into the studio's skin registry
(``on_card.write_skin_library``); each draw registers a callback that writes ``skin <n>``, ``n``
counting the skin's draws, to the module's ``LOG``. A card is drawn on a page as the canvas draws
it, through a real ``UINode`` (``on_card.py``), and goes as the canvas lets it go
(``UINode.teardown_subscriptions``).
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.barn.builtin.types import FLOAT
from tests.conftest import make_node
from tests.ui.skin.on_card import SKIN_PRELUDE, WIDGET_PRELUDE, SkinLibrary

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


def _owning_skin(*, log: str = "[]", draws_widget: bool = False, fails: bool = False) -> str:
    """A skin module that registers one cleanup per draw; ``log`` is the expression of its ``LOG``."""
    widget = (
        '        self.render_widget(wrapper.node.ports["probe"], wrapper.node_id)\n' if draws_widget else ""
    )
    fail = '        raise RuntimeError("the render fails")\n' if fails else ""
    return (
        SKIN_PRELUDE
        + f"""
import importlib

LOG = {log}
DRAWS = []


@skin(label="OwningSkin")
class OwningSkin(BaseSkin):
    def render(self, main_card, wrapper, *, on_stage):
        main_card.classes("node-card drag-handle zoom-pan-lod0")
        n = len(DRAWS)
        DRAWS.append(n)
        self.on_card_cleanup(wrapper.node_id, lambda: LOG.append(f"skin {{n}}"))
{widget}{fail}"""
    )


def _node(graph: Any, library: SkinLibrary) -> Any:
    wrapper = make_node(graph, _ADD)
    wrapper.node.props.skin = library.key("owning_skin", "OwningSkin")
    return wrapper


async def test_a_skin_cleanup_waits_for_the_card_to_go(cards, graph, skin_library):
    library = skin_library({"owning_skin": _owning_skin()})
    card = await cards.draw(_node(graph, library))
    log = library.module("owning_skin").LOG
    assert log == []

    card.ui_node.teardown_subscriptions()

    assert log == ["skin 0"]


async def test_a_skin_cleanup_runs_once(cards, graph, skin_library):
    library = skin_library({"owning_skin": _owning_skin()})
    card = await cards.draw(_node(graph, library))
    drawn = card.ui_node.current_ui_card
    assert drawn is not None

    drawn.cleanup()
    drawn.cleanup()

    assert library.module("owning_skin").LOG == ["skin 0"]


async def test_a_redraw_releases_the_draw_it_replaces_alone(cards, graph, skin_library):
    library = skin_library({"owning_skin": _owning_skin()})
    card = await cards.draw(_node(graph, library))
    log = library.module("owning_skin").LOG

    card.redraw()
    assert log == ["skin 0"]
    card.ui_node.teardown_subscriptions()
    assert log == ["skin 0", "skin 1"]


async def test_a_failed_render_releases_what_it_registered_at_once(cards, graph, skin_library):
    library = skin_library({"owning_skin": _owning_skin(fails=True)})

    await cards.draw(_node(graph, library))

    assert library.module("owning_skin").LOG == ["skin 0"]


def _logging_widget() -> str:
    """A widget module that writes ``widget`` to its ``LOG`` when it is released."""
    return (
        WIDGET_PRELUDE
        + """
LOG = []


@widget(description="A probe that logs its release")
class ProbeWidget(BaseWidget):
    def build(self):
        return ui.label("probe")

    def _on_cleanup(self):
        LOG.append("widget")
"""
    )


async def test_a_skin_cleanup_runs_after_the_cards_widgets(cards, graph, skin_library, widget_library):
    widgets = widget_library({"probe": _logging_widget()})
    log_module = widgets.module("probe").__name__
    library = skin_library(
        {"owning_skin": _owning_skin(log=f"importlib.import_module({log_module!r}).LOG", draws_widget=True)}
    )
    wrapper = _node(graph, library)
    wrapper.node.add(FLOAT.as_inlet("probe", label="Probe", widget_key=widgets.key("probe", "ProbeWidget")))
    card = await cards.draw(wrapper)
    assert "probe" in card.labels()

    card.ui_node.teardown_subscriptions()

    assert widgets.module("probe").LOG == ["widget", "skin 0"]
