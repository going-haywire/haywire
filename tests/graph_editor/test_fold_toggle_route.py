"""A click on a fold's header writes through the card's edit route: undo, unsaved and level mode apply.

A real graph editor (``tests/graph_editor/real_editor.py``) draws a Fold Probe's card, its ``solver``
fold open and its ``advanced`` fold closed. A test clicks a fold's header on the card
(``data-hw-fold-id``) and reads the node's fold value, the undo history, whether the document has
something to save, and the card on the page. The level's mode comes from the principal's tier.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from nicegui.testing.user_interaction import UserInteraction

from haybale_graph_editor.skins.split_skin import SplitNodeSkin
from haywire.core.access import AccessTier, access_provider, set_access_provider
from haywire.ui.components.number.drag import NumberDrag
from tests.access_stubs import TierStub
from tests.graph_editor.real_editor import OpenGraph, canvas_of, open_graph_editor
from tests.ui.user_wait import eventually

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_FOLDS = "haybale-testing:node:FoldProbeNode"


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def tier() -> Iterator[Any]:
    """Set the principal's tier for the rest of the test: ``tier(AccessTier.VIEW)``; restored after."""
    previous = access_provider()
    yield lambda t: set_access_provider(TierStub(lambda _name: t))
    set_access_provider(previous)


async def _opened(user: Any, studio: Any, tmp_path: Path, prepare: Any = None) -> OpenGraph:
    """A Fold Probe's card on the canvas; the document saved, so nothing to save and nothing to undo."""
    opened = await open_graph_editor(user, studio, nodes=[_FOLDS], prepare=prepare)
    opened.entry.graph.force_validation()  # the studio's tick has run since the graph was made
    opened.entry.save(save_as=tmp_path / "a.haywire")
    assert not opened.entry.unsaved
    assert await eventually(lambda: _header(user, opened, "solver") is not None), (
        "the canvas has drawn the card"
    )
    return opened


def _card(user: Any, opened: OpenGraph) -> Any:
    node = opened.nodes[0]
    return next((el for el in canvas_of(user).descendants() if el.props.get("data-node-id") == node), None)


def _header(user: Any, opened: OpenGraph, fold: str) -> Any:
    card = _card(user, opened)
    if card is None:
        return None
    return next((el for el in card.descendants() if el.props.get("data-hw-fold-id") == fold), None)


def _click(user: Any, opened: OpenGraph, fold: str) -> None:
    UserInteraction(user, {_header(user, opened, fold)}, None).click()


def _open(opened: OpenGraph, fold: str) -> bool:
    return opened.entry.graph.get_node_wrapper(opened.nodes[0]).node.value(fold)


async def test_a_fold_toggle_in_edit_is_one_undo_step(studio_user, studio, tmp_path):
    opened = await _opened(studio_user, studio, tmp_path)
    assert _open(opened, "solver") is True

    _click(studio_user, opened, "solver")

    assert _open(opened, "solver") is False
    assert opened.entry.editor.undo()
    assert _open(opened, "solver") is True
    assert not opened.entry.editor.can_undo()


async def test_a_fold_toggle_in_operate_marks_unsaved_and_records_nothing(
    studio_user, studio, tier, tmp_path
):
    tier(AccessTier.OPERATE)
    opened = await _opened(studio_user, studio, tmp_path)

    _click(studio_user, opened, "solver")

    assert _open(opened, "solver") is False
    assert not opened.entry.editor.can_undo()
    assert await eventually(lambda: opened.entry.unsaved)


async def test_a_fold_toggle_in_view_is_refused_and_the_header_stays_open(
    studio_user, studio, tier, tmp_path
):
    tier(AccessTier.VIEW)
    opened = await _opened(studio_user, studio, tmp_path)

    _click(studio_user, opened, "solver")

    assert _open(opened, "solver") is True
    assert _header(studio_user, opened, "solver").props["data-hw-fold-open"] == "true"
    assert not opened.entry.editor.can_undo()


async def test_undoing_a_fold_toggle_redraws_the_card(studio_user, studio, tmp_path):
    """The fold's children come back: the card is drawn anew, not restyled."""
    opened = await _opened(studio_user, studio, tmp_path)
    _click(studio_user, opened, "solver")
    opened.entry.graph.force_validation()
    drawn = {el.id for el in _card(studio_user, opened).descendants()}

    assert opened.entry.editor.undo()
    opened.entry.graph.force_validation()

    redrawn = {el.id for el in _card(studio_user, opened).descendants()}
    assert drawn - redrawn, "the old face is gone"
    assert redrawn - drawn, "a new face is drawn in its place"
    assert _header(studio_user, opened, "solver").props["data-hw-fold-open"] == "true"


def _split(entry: Any) -> None:
    (wrapper,) = entry.graph.node_wrappers.values()
    wrapper.node.props.skin = SplitNodeSkin.class_identity.registry_key


async def test_the_split_skin_draws_a_fold_as_one_toggle_row(studio_user, studio, tmp_path):
    opened = await _opened(studio_user, studio, tmp_path, prepare=_split)
    assert _open(opened, "advanced") is False

    def headers() -> list[Any]:
        return [
            el
            for el in _card(studio_user, opened).descendants()
            if el.props.get("data-hw-fold-id") == "advanced"
        ]

    def fields() -> int:
        return len([el for el in _card(studio_user, opened).descendants() if isinstance(el, NumberDrag)])

    assert len(headers()) == 1
    closed = fields()

    _click(studio_user, opened, "advanced")
    opened.entry.graph.force_validation()

    assert _open(opened, "advanced") is True
    assert len(headers()) == 1
    assert await eventually(lambda: fields() == closed + 1), "the fold's one field shows"
