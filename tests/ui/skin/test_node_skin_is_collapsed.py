"""NodeSkin.is_collapsed — the Node collapse resolver every skin's render()
consults once, up front, to pick its fold-vs-unfold branch.

Replaces the deleted NodeVisibility/resolve_node_visibility (see ADR 0032's
"Superseded" section, 2026-09). Collapse is node-only: the node's own
``props.collapsed`` decides, and a card is unfolded by default. ErrorNodeSkin
never folds: a broken node's card must not hide that anything is wrong.

A card is drawn on a page as the canvas draws it, through the studio's
``SkinFactory`` and a real ``UINode`` (``on_card.py``), with the default skin.
"""

from __future__ import annotations

import pathlib

import pytest

from tests.conftest import make_node

pytestmark = [pytest.mark.integration, pytest.mark.anyio]

_PRINT = "haybale-testing:node:PrintProbeNode"


def _port_labels(wrapper) -> set[str]:
    return {port.label for port in wrapper.node.ports.values() if not port.is_fold and port.label}


async def test_a_card_is_unfolded_by_default(cards, graph):
    wrapper = make_node(graph, _PRINT)

    card = await cards.draw(wrapper)

    assert _port_labels(wrapper) <= set(card.labels())


async def test_a_collapsed_node_draws_a_folded_card(cards, graph):
    """Collapse is node-only: the write that must reach the card is the node's own.

    The canvas redraws a card on a change to one of its node's redraw fields, ``collapsed`` one.
    """
    wrapper = make_node(graph, _PRINT)
    card = await cards.draw(wrapper)

    wrapper.node.props.collapsed = True
    card.redraw()

    assert not _port_labels(wrapper) & set(card.labels())


async def test_the_error_card_never_folds(cards, graph):
    wrapper = make_node(graph, _PRINT)
    wrapper.node.props.skin = "no-library:skin:Missing"
    wrapper.node.props.collapsed = True

    card = await cards.draw(wrapper)

    assert "error-node-card" in card.frame().classes
    assert _port_labels(wrapper) <= set(card.labels())


class TestSkinsHonourNodeCollapse:
    """ADR 0032 decision 7: skins honour Node collapse, the framework does not
    enforce it. Nothing can cover a third-party skin, so this covers ours: a
    scan of the skin folders for an invariant (CS-V2), since "does this skin
    consult the axis" is not observable from one rendered card.

    A skin that ignores it renders every port unfolded — slower, never broken.
    """

    _ROOT = pathlib.Path(__file__).resolve().parents[3]

    # Every in-repo directory that holds node skins. A new one added without
    # being listed here is invisible to this check, which is what
    # `test_every_known_skin_dir_exists` is for.
    _SKIN_DIRS = (
        _ROOT / "barn/haybale-graph-editor/haybale_graph_editor/skins",
        _ROOT / "packages/haywire-core/src/haywire/barn/builtin/skins",
    )

    # Skins that ignore collapse ON PURPOSE. Each entry is a decision, not a
    # backlog item — adding one means arguing why that card should stay
    # full-size when the user folds every node in the graph.
    #
    # The error skin is NOT here. It ignores collapse, but explicitly — see
    # test_the_error_card_never_folds above — and it still calls get_visible_ports(),
    # a symbol this sweep also accepts as "consults the port-list contract".
    _EXEMPT = {
        # Already a bare dot on a wire — a folded card would be BIGGER, and it
        # has no labels or widgets for a rank to remove.
        "reroute_skin.py",
        # A note is its text: no labels or widgets for a rank to remove, and its
        # unlinked slots are already hidden until hover.
        "annotation_skin.py",
    }

    def test_every_known_skin_dir_exists(self):
        """Guard the premise — a stale path makes the sweep below vacuous."""
        for directory in self._SKIN_DIRS:
            assert directory.is_dir(), f"skin directory not found: {directory}"
        assert (self._SKIN_DIRS[0] / "stacked_skin.py").is_file()

    def test_every_non_exempt_skin_consults_the_port_list_contract(self):
        unaware = []
        for directory in self._SKIN_DIRS:
            for path in sorted(directory.glob("*_skin.py")):
                if path.name in self._EXEMPT:
                    continue
                source = path.read_text()
                if not any(
                    token in source for token in ("is_collapsed", "get_visible_ports", "get_folded_ports")
                ):
                    unaware.append(str(path.relative_to(self._ROOT)))

        assert not unaware, (
            f"{unaware} render node cards without consulting is_collapsed() or "
            f"either port-list method. They will draw every port unfolded, so "
            f"graph-level collapse silently does nothing for nodes using them. "
            f"Wire them, or add them to _EXEMPT with a reason."
        )

    def test_exempt_skins_still_exist(self):
        """A rename would otherwise turn an exemption into a silent hole."""
        present = {p.name for d in self._SKIN_DIRS for p in d.glob("*_skin.py")}
        missing = self._EXEMPT - present
        assert not missing, f"{sorted(missing)} no longer exist — update _EXEMPT"
