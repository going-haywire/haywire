"""A reload of a skin, or of a widget, redraws each card drawn with it, and no card that let go of it.

The expected behaviour is ``SkinFactory``'s docstrings (``add_factory_lifecycle_subscriber``,
``remove_factory_lifecycle_subscriber``, ``_listen_on_skin_lifecycle_event``) and
``UINode.teardown_subscriptions``':

- a node's patch card and its stage card may draw with different skins; a reload of either skin
  redraws the card drawn with it (the node's other card redraws too: reported, not pinned);
- a card redrawn with another skin no longer hears its old one;
- releasing one card (``teardown_subscriptions``, as the canvas does when the card goes) stops its
  redraws; the node's other card still hears its skin, and its widgets' reloads, since the node's
  widget tracking ends only with its last card.

The skins and the widget are a library's, written under ``tmp_path`` and scanned into the studio's
registries (``on_card.write_skin_library``); a reload is the file's change as the library's file
watcher reports it, which the registry answers with its own lifecycle event. A card is drawn on a
page as the canvas draws it, through a real ``UINode`` (``on_card.py``). A redraw replaces the card
(its frame is a new element) and shows what the reloaded module draws.
"""

from __future__ import annotations

from typing import Any

import pytest

from haywire.barn.builtin.types import FLOAT
from tests.conftest import make_node
from tests.ui.skin.on_card import SKIN_PRELUDE, WIDGET_PRELUDE, Card, SkinLibrary

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_ADD = "haybale-testing:node:AddFloatProbeNode"


def _skin(name: str, mark: str) -> str:
    """A skin module whose card shows ``mark``."""
    return (
        SKIN_PRELUDE
        + f'''
@skin(label="{name}")
class {name}(BaseSkin):
    def render(self, main_card, wrapper, *, on_stage):
        main_card.classes("node-card drag-handle zoom-pan-lod0")
        with main_card:
            ui.label("{mark}")
'''
    )


def _skins(skin_library: Any) -> SkinLibrary:
    return skin_library(
        {"patch_skin": _skin("PatchSkin", "patch 1"), "stage_skin": _skin("StageSkin", "stage 1")}
    )


def _node(graph: Any, library: SkinLibrary, *, patch: str = "PatchSkin", stage: str = "StageSkin") -> Any:
    wrapper = make_node(graph, _ADD)
    wrapper.node.props.skin = library.key(_module(patch), patch)
    wrapper.node.props.stage_skin = library.key(_module(stage), stage)
    return wrapper


def _module(name: str) -> str:
    return {"PatchSkin": "patch_skin", "StageSkin": "stage_skin"}[name]


class _Drawn:
    """Whether a card was redrawn since it was first seen: its frame is then another element."""

    def __init__(self, card: Card) -> None:
        self.card = card
        self.first = card.frame().id

    def redrawn(self) -> bool:
        return self.card.frame().id != self.first


@pytest.mark.parametrize(
    ("view", "module", "name"), [(0, "patch_skin", "PatchSkin"), (1, "stage_skin", "StageSkin")]
)
async def test_a_reload_of_either_skin_of_a_node_redraws_the_card_drawn_with_it(
    cards, graph, skin_library, view, module, name
):
    """Whether the node's other card redraws too is left open: it does, which the PR reports."""
    library = _skins(skin_library)
    drawn = await cards.draw_views(_node(graph, library))

    library.change(module, _skin(name, "reloaded"))

    assert drawn[view].labels() == ["reloaded"]


async def test_a_card_redrawn_with_another_skin_no_longer_hears_its_old_one(cards, graph, skin_library):
    library = _skins(skin_library)
    wrapper = _node(graph, library)
    card = await cards.draw(wrapper)
    wrapper.node.props.skin = library.key("stage_skin", "StageSkin")
    card.redraw()
    seen = _Drawn(card)

    library.change("patch_skin", _skin("PatchSkin", "patch 2"))

    assert not seen.redrawn()
    library.change("stage_skin", _skin("StageSkin", "stage 2"))
    assert card.labels() == ["stage 2"]


async def test_a_released_card_hears_no_reload_and_the_nodes_other_card_still_does(
    cards, graph, skin_library
):
    library = _skins(skin_library)
    patch, stage = await cards.draw_views(_node(graph, library))
    patch_seen = _Drawn(patch)

    patch.ui_node.teardown_subscriptions()
    library.change("patch_skin", _skin("PatchSkin", "patch 2"))
    library.change("stage_skin", _skin("StageSkin", "stage 2"))

    assert not patch_seen.redrawn()
    assert patch.labels() == ["patch 1"]
    assert stage.labels() == ["stage 2"]


def _widget(mark: str) -> str:
    """A widget module whose control shows ``mark``."""
    return (
        WIDGET_PRELUDE
        + f'''
@widget(description="A probe that shows a fixed text")
class ProbeWidget(BaseWidget):
    def build(self):
        return ui.label("{mark}")
'''
    )


async def test_a_widget_reload_still_redraws_the_card_left_after_the_other_goes(
    cards, graph, widget_library
):
    library = widget_library({"probe": _widget("widget 1")})
    wrapper = make_node(graph, _ADD)
    wrapper.node.add(FLOAT.as_inlet("probe", label="Probe", widget_key=library.key("probe", "ProbeWidget")))
    patch, stage = await cards.draw_views(wrapper)
    assert "widget 1" in stage.labels()
    patch_seen = _Drawn(patch)

    patch.ui_node.teardown_subscriptions()
    library.change("probe", _widget("widget 2"))

    assert "widget 2" in stage.labels()
    assert not patch_seen.redrawn()
