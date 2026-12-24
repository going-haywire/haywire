"""Every skin's card shows the diagnostics and comment markers: ``BaseSkin`` draws them after ``render``.

``BaseSkin.render_markers``' docstring is the contract: it runs after ``render`` for every card,
so a skin that knows nothing of markers still shows them; the diagnostics badge stands for a
warning, an error or a deprecated node, the comment badge for a comment; the stage, a
performance view, shows neither; a skin that overrides the hook draws what it says. The
``@node`` docstring adds that a node's ``deprecation_warning`` is shown on its card.

The skins are a library of their own (``on_card.write_skin_library``), and so is the deprecated
node, a node library scanned into the studio's node registry. Each card is drawn as the canvas
draws it (``on_card.py``). A marker is a button carrying the node's id, which is how the
canvas finds the node a badge belongs to.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import pytest
from nicegui import ui

from haywire.core.node.node_warning import NodeWarning
from haywire.core.node.registry import NodeRegistry
from tests.conftest import make_node
from tests.ui.skin.on_card import SKIN_PRELUDE, Card, SkinLibrary, drop_skin_libraries, write_skin_library

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

SKINS = (
    SKIN_PRELUDE
    + """

@skin(label="Plain")
class PlainSkin(BaseSkin):
    \"\"\"A skin that knows nothing about markers.\"\"\"

    def render(self, main_card, wrapper, *, on_stage):
        with main_card.classes("node-card drag-handle zoom-pan-lod0"):
            ui.label("body")


@skin(label="Quiet")
class QuietSkin(PlainSkin):
    def render_markers(self, card, wrapper, *, on_stage):
        pass
"""
)

NODES = """\
from haywire.api import FLOAT, BaseNode, ExecutionContext, node


@node(label="Going", deprecation_warning="Going away.")
class GoingNode(BaseNode):
    def init(self):
        self.add(FLOAT.as_inlet(id="value", label="Value"))

    def worker(self, context: ExecutionContext, value: float) -> str | None:
        return None
"""


@pytest.fixture(scope="module")
def libraries(tmp_path_factory: pytest.TempPathFactory, library_system: Any) -> Iterator[dict[str, str]]:
    """The two skins and the deprecated node, each a library of its own, registered once for the file."""
    from haywire.ui.skin.registry import SkinRegistry

    with pytest.MonkeyPatch.context() as monkeypatch:
        root = tmp_path_factory.mktemp("markers")
        skins: SkinLibrary = write_skin_library(
            root, monkeypatch, {"marker_skins": SKINS}, library_system.injector.get(SkinRegistry)
        )
        nodes: SkinLibrary = write_skin_library(
            root, monkeypatch, {"going": NODES}, library_system.injector.get(NodeRegistry), "nodes"
        )
        yield {
            "plain": skins.key("marker_skins", "PlainSkin"),
            "quiet": skins.key("marker_skins", "QuietSkin"),
            "going": nodes.key("going", "GoingNode"),
        }
        drop_skin_libraries(skins, nodes)


def _markers(card: Card) -> list[str]:
    """The node ids the card's marker buttons carry, one per marker."""
    return [
        str(el.props["data-node-id"]) for el in card.with_prop("data-node-id") if isinstance(el, ui.button)
    ]


def _warn(wrapper: Any) -> None:
    wrapper.state.add_warning(NodeWarning(message="careful", source_version=None, kind="compatibility"))


async def _draw(cards: Any, wrapper: Any, skin_key: str, *, stage: bool = False) -> Card:
    if stage:
        wrapper.node.props.stage_skin = skin_key
    else:
        wrapper.node.props.skin = skin_key
    card = await cards.draw(wrapper, stage=stage)
    assert "body" in card.labels(), "the card was not drawn with the test's skin"
    return card


@pytest.fixture
def wrapper(graph: Any) -> Any:
    return make_node(graph, "haybale-testing:node:AddFloatProbeNode")


async def test_a_plain_skin_shows_the_warning_badge(cards, wrapper, libraries):
    _warn(wrapper)

    assert _markers(await _draw(cards, wrapper, libraries["plain"])) == [wrapper.node_id]


async def test_a_deprecated_node_shows_the_warning_badge(cards, graph, libraries):
    """The badge is where a card says its node is deprecated; nothing else on the card does."""
    going = make_node(graph, libraries["going"])

    assert _markers(await _draw(cards, going, libraries["plain"])) == [going.node_id]


async def test_a_plain_skin_shows_the_comment_badge(cards, wrapper, libraries):
    wrapper.node.props.comment = "a note"

    assert _markers(await _draw(cards, wrapper, libraries["plain"])) == [wrapper.node_id]


async def test_a_node_with_nothing_to_mark_has_no_marker(cards, wrapper, libraries):
    assert _markers(await _draw(cards, wrapper, libraries["plain"])) == []


async def test_the_stage_shows_no_marker(cards, wrapper, libraries):
    _warn(wrapper)
    wrapper.node.props.comment = "a note"

    assert _markers(await _draw(cards, wrapper, libraries["plain"], stage=True)) == []


async def test_a_skin_overriding_the_hook_draws_none(cards, wrapper, libraries):
    _warn(wrapper)

    assert _markers(await _draw(cards, wrapper, libraries["quiet"])) == []
