"""The node search on the graph canvas (#488): opened by Shift+A or from the canvas menu.

During a wire drag a click on empty canvas opens it too. It opens at the pointer with its
field focused, is driven from the keyboard, creates the node where it opened, and takes over
a connection being dragged.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Page, expect

from tests.ui.harness.nav import goto_ready, next_frames, wait_for_canvas_settled, wait_until

_PATH = "/graph-node-search"

pytestmark = pytest.mark.ui

#: A closed Popup stays in the DOM, hidden (v-show); only an open one is visible.
_OVERLAY = ".hw-popup-overlay"
_POPUP = f"{_OVERLAY}:visible"
_RESULT = f"{_POPUP} .q-btn"
_HIGHLIGHTED = f"{_POPUP} .q-btn.hw-list-item-active"


def _open(page: Page, harness, query: str = "") -> None:
    goto_ready(page, f"{harness}{_PATH}{query}")
    page.wait_for_selector(".connection-pin")
    wait_for_canvas_settled(page)


def _node_ids(page: Page) -> set[str]:
    """Ids of the node cards on the canvas."""
    return set(
        page.evaluate(
            """() => [...document.querySelectorAll('[data-node-id]')]
                .filter(n => n.querySelector('.node-card'))
                .map(n => n.dataset.nodeId)"""
        )
    )


def _edge_ids(page: Page) -> list[str]:
    return page.evaluate(
        "() => [...new Set([...document.querySelectorAll('path[data-edge-id]')]"
        ".map(e => e.getAttribute('data-edge-id')))]"
    )


def _empty_spot(page: Page) -> dict:
    """A screen point on the canvas below both nodes, clear of every card."""
    return page.evaluate(
        """() => {
            const cards = [...document.querySelectorAll('.node-card')].map(c => c.getBoundingClientRect());
            const bottom = Math.max(...cards.map(r => r.bottom));
            const left = Math.min(...cards.map(r => r.left));
            return { x: left + 20, y: bottom + 60 };
        }"""
    )


def _pin_center(page: Page, id_fragment: str) -> dict:
    return page.evaluate(
        """(frag) => {
            const pin = [...document.querySelectorAll('.connection-pin')].find(e => e.id.includes(frag));
            const r = pin.getBoundingClientRect();
            return { x: r.left + r.width / 2, y: r.top + r.height / 2 };
        }""",
        id_fragment,
    )


def _spot_below(page: Page, id_fragment: str) -> dict:
    """A screen point on the canvas below the card of the pin *id_fragment*, clear of every card."""
    return page.evaluate(
        """(frag) => {
            const pin = [...document.querySelectorAll('.connection-pin')].find(e => e.id.includes(frag));
            const r = pin.closest('.node-card').getBoundingClientRect();
            return { x: r.left + 20, y: r.bottom + 60 };
        }""",
        id_fragment,
    )


def _drag_to_search(page: Page, pin_fragment: str) -> None:
    """Start a connection from the pin *pin_fragment* and open the search mid-drag."""
    outlet = _pin_center(page, pin_fragment)
    page.mouse.move(outlet["x"], outlet["y"])
    page.mouse.click(outlet["x"], outlet["y"])
    next_frames(page)
    spot = _spot_below(page, "@BeginPlayProbe")
    page.mouse.move(spot["x"], spot["y"])
    page.keyboard.press("Shift+A")
    page.wait_for_selector(_POPUP)
    assert wait_until(page, lambda: _search_focused(page))


def _search_focused(page: Page) -> bool:
    return page.evaluate(
        f"""() => {{
            const a = document.activeElement;
            return a instanceof HTMLInputElement && a.closest('{_OVERLAY}') !== null;
        }}"""
    )


def _press_shift_a_at(page: Page, at: dict) -> None:
    page.mouse.move(at["x"], at["y"])
    page.mouse.click(at["x"], at["y"])  # the canvas's slot becomes the keyboard's target
    page.keyboard.press("Shift+A")
    page.wait_for_selector(_POPUP)


def test_shift_a_opens_the_search_with_its_field_focused(page: Page, harness):
    """The user types at once: the field has focus without a click."""
    _open(page, harness)

    _press_shift_a_at(page, _empty_spot(page))

    assert wait_until(page, lambda: _search_focused(page))


def test_enter_creates_the_first_result_where_the_search_opened(page: Page, harness):
    _open(page, harness)
    before = _node_ids(page)
    spot = _empty_spot(page)
    _press_shift_a_at(page, spot)
    assert wait_until(page, lambda: _search_focused(page)), "the search takes the focus"

    page.keyboard.type("probe print")
    expect(page.locator(_HIGHLIGHTED)).to_have_count(1)
    page.keyboard.press("Enter")

    assert wait_until(page, lambda: len(_node_ids(page)) == len(before) + 1)
    (new_id,) = _node_ids(page) - before
    box = page.locator(f'[data-node-id="{new_id}"] .node-card').first.bounding_box()
    assert box is not None
    assert abs(box["x"] - spot["x"]) < 24 and abs(box["y"] - spot["y"]) < 24, (box, spot)  # noqa: PT018
    # The search, the popup with the field: the new node is selected, and the selection
    # toolbar, a popup too, opens over it a moment later (#590).
    expect(page.locator(f"{_POPUP} input")).to_have_count(0)


def test_arrow_down_moves_the_highlight_to_the_next_result(page: Page, harness):
    _open(page, harness)
    _press_shift_a_at(page, _empty_spot(page))
    assert wait_until(page, lambda: _search_focused(page)), "the search takes the focus"

    # One input event, so the results are drawn once: typing redraws them per key.
    page.locator(f"{_POPUP} input").fill("probe")
    results = page.locator(_RESULT)
    expect(results.nth(1)).to_be_visible()
    second = results.nth(1).get_attribute("id")
    page.keyboard.press("ArrowDown")

    expect(page.locator(_HIGHLIGHTED)).to_have_count(1)
    expect(page.locator(_HIGHLIGHTED)).to_have_attribute("id", second or "")


def test_escape_closes_the_search_and_creates_nothing(page: Page, harness):
    _open(page, harness)
    before = _node_ids(page)
    _press_shift_a_at(page, _empty_spot(page))
    assert wait_until(page, lambda: _search_focused(page)), "the search takes the focus"

    page.keyboard.type("print")
    page.keyboard.press("Escape")

    expect(page.locator(_POPUP)).to_have_count(0)
    assert _node_ids(page) == before


def test_shift_a_during_a_wire_drag_wires_the_picked_node(page: Page, harness):
    _open(page, harness)
    before = _node_ids(page)
    outlet = _pin_center(page, "exec@BeginPlayProbe")
    page.mouse.move(outlet["x"], outlet["y"])
    page.mouse.click(outlet["x"], outlet["y"])  # starts the connection
    next_frames(page)
    spot = _empty_spot(page)
    page.mouse.move(spot["x"], spot["y"])
    page.keyboard.press("Shift+A")
    page.wait_for_selector(_POPUP)
    assert wait_until(page, lambda: _search_focused(page)), "the search takes the focus"

    page.keyboard.type("print probe")
    expect(page.locator(_HIGHLIGHTED)).to_have_count(1)
    page.keyboard.press("Enter")

    assert wait_until(page, lambda: len(_node_ids(page)) == len(before) + 1)
    (new_id,) = _node_ids(page) - before
    assert wait_until(page, lambda: any(new_id in edge for edge in _edge_ids(page))), _edge_ids(page)


def test_shift_a_during_a_wire_drag_types_the_token_of_the_dragged_type(page: Page, harness):
    """Only the nodes the dragged wire fits are listed, and typing narrows them further (#489)."""
    _open(page, harness)
    outlet = _pin_center(page, "exec@BeginPlayProbe")
    page.mouse.move(outlet["x"], outlet["y"])
    page.mouse.click(outlet["x"], outlet["y"])
    next_frames(page)
    spot = _empty_spot(page)
    page.mouse.move(spot["x"], spot["y"])
    page.keyboard.press("Shift+A")
    page.wait_for_selector(_POPUP)
    assert wait_until(page, lambda: _search_focused(page))

    field = page.locator(f"{_POPUP} input")
    expect(field).to_have_value("in:EXEC ")
    expect(page.locator(_HIGHLIGHTED)).to_have_count(1)
    # The cursor is after the token: what the user types follows it.
    page.keyboard.type("print")
    expect(field).to_have_value("in:EXEC print")


def test_a_drag_from_an_array_types_the_token_of_the_array_and_its_items(page: Page, harness):
    """Every array has the same registry key; the token names the items too (#489)."""
    _open(page, harness, "?arrays=1")
    _drag_to_search(page, "array_string_outlet@EdgeLinkProbe")

    expect(page.locator(f"{_POPUP} input")).to_have_value("in:ARRAY[TEST_STRING] ")


def test_a_drag_from_an_array_wires_an_array_inlet_whose_items_its_items_convert_into(page: Page, harness):
    """Edge Link Probe's only array inlet takes TEST_STRING items; TEST_INT reaches TEST_STRING in two
    adapters, which the edge puts into ARRAY → ARRAY, so a TEST_INT array is wired to it (#509).
    """
    _open(page, harness, "?arrays=1")
    before = _node_ids(page)
    _drag_to_search(page, "array_int_outlet@EdgeLinkProbe")

    page.locator(f"{_POPUP} input").fill("edge link probe")
    expect(page.locator(_HIGHLIGHTED)).to_have_count(1)
    page.keyboard.press("Enter")

    assert wait_until(page, lambda: len(_node_ids(page)) == len(before) + 1)
    (new_id,) = _node_ids(page) - before
    assert wait_until(
        page, lambda: any(f"{new_id}[pooled_array_string_inlet]" in edge for edge in _edge_ids(page))
    ), _edge_ids(page)


@pytest.mark.parametrize("focus_in_field", [True, False])
def test_escape_during_a_wire_drag_resumes_the_drag(page: Page, harness, focus_in_field):
    """Closing the search without a pick hands the wire back to the pointer, as the canvas menu does.

    With the focus outside the field the popup closes too, rather than the canvas dropping the
    wire under an open search; and the resumed drag draws one preview wire, not a second one
    beside a stale copy (live check, #488).
    """
    _open(page, harness)
    outlet = _pin_center(page, "exec@BeginPlayProbe")
    page.mouse.move(outlet["x"], outlet["y"])
    page.mouse.click(outlet["x"], outlet["y"])
    next_frames(page)
    spot = _empty_spot(page)
    page.mouse.move(spot["x"], spot["y"])
    page.keyboard.press("Shift+A")
    page.wait_for_selector(_POPUP)
    assert wait_until(page, lambda: _search_focused(page))
    if not focus_in_field:
        page.evaluate("() => document.activeElement.blur()")

    page.keyboard.press("Escape")

    expect(page.locator(_POPUP)).to_have_count(0)
    preview = page.locator("#connection-svg path.hw-edge-preview")
    page.mouse.move(spot["x"] + 30, spot["y"] + 10)
    expect(preview).to_have_count(1)


def test_the_search_opened_near_the_bottom_stays_inside_the_window(page: Page, harness):
    """Live check: opened low, the results grew past the window's bottom edge (#488)."""
    page.set_viewport_size({"width": 1280, "height": 560})
    _open(page, harness)
    _press_shift_a_at(page, {"x": _empty_spot(page)["x"], "y": 540})  # the canvas is 600 px high
    assert wait_until(page, lambda: _search_focused(page)), "the search takes the focus"

    page.locator(f"{_POPUP} input").fill("e")
    expect(page.locator(_RESULT).nth(9)).to_be_attached()  # more results than fit below the spot

    card = page.locator(f"{_POPUP} .hw-popup-card").bounding_box()
    assert card is not None
    assert card["y"] >= 0 and card["y"] + card["height"] <= 560, card  # noqa: PT018
    expect(page.locator(f"{_POPUP} input")).to_be_in_viewport()


def test_the_results_scroll_and_the_highlighted_one_stays_in_view(page: Page, harness):
    _open(page, harness)
    _press_shift_a_at(page, _empty_spot(page))
    assert wait_until(page, lambda: _search_focused(page)), "the search takes the focus"

    page.locator(f"{_POPUP} input").fill("e")
    results = page.locator(_RESULT)
    expect(results.nth(9)).to_be_attached()
    expect(results.last).not_to_be_in_viewport()  # below the list's fold
    page.keyboard.press("ArrowUp")  # wraps round to the last result

    expect(page.locator(_HIGHLIGHTED)).to_have_attribute("id", results.last.get_attribute("id") or "")
    expect(page.locator(_HIGHLIGHTED)).to_be_in_viewport()


def test_the_canvas_menu_has_no_search_field_and_its_icon_opens_the_search(page: Page, harness):
    _open(page, harness)
    spot = _empty_spot(page)
    page.mouse.click(spot["x"], spot["y"], button="right")
    page.wait_for_selector(_POPUP)
    expect(page.locator(f"{_POPUP} .q-btn").first).to_be_visible()  # the menu drew its toolbar
    expect(page.locator(f"{_POPUP} input")).to_have_count(0)

    page.locator(f"{_POPUP} .q-btn", has_text="manage_search").click()

    assert wait_until(page, lambda: _search_focused(page))
    expect(page.locator(_POPUP)).to_have_count(1)


def _spot_with_no_suggestion(page: Page) -> dict:
    """A point on empty canvas where the dragged wire suggests no pin, so a click there commits to none.

    Within reach of a compatible pin (``suggestionProximityRange``) the canvas draws a suggestion and
    a click commits to it; the point is found by moving the pointer, from the far corner in.
    """
    box = page.locator(".zoom-pan-container").first.bounding_box()
    assert box is not None
    for y in range(int(box["y"] + box["height"]) - 30, int(box["y"]), -40):
        for x in range(int(box["x"] + box["width"]) - 30, int(box["x"]), -40):
            # Empty canvas: the graph canvas's own element, off every card (the minimap is not it).
            empty = page.evaluate(
                """([x, y]) => {
                    const hit = document.elementFromPoint(x, y);
                    const canvas = document.querySelector('.graph-canvas');
                    return !!hit && !!canvas && canvas.contains(hit) && !hit.closest('[data-node-id]');
                }""",
                [x, y],
            )
            if not empty:
                continue
            page.mouse.move(x, y)
            next_frames(page)
            if page.locator(".connection-suggestion-nearest").count() == 0:
                return {"x": x, "y": y}
    raise AssertionError("no canvas point out of every compatible pin's reach")


def test_a_click_on_empty_canvas_during_a_wire_drag_opens_the_search_for_the_dragged_type(
    page: Page, harness
):
    """A click away from every pin opens the search where Shift+A would, and carries the drag."""
    _open(page, harness)
    outlet = _pin_center(page, "exec@BeginPlayProbe")
    page.mouse.move(outlet["x"], outlet["y"])
    page.mouse.click(outlet["x"], outlet["y"])  # starts the connection
    next_frames(page)
    spot = _spot_with_no_suggestion(page)

    page.mouse.click(spot["x"], spot["y"])

    page.wait_for_selector(_POPUP)
    assert wait_until(page, lambda: _search_focused(page))
    expect(page.locator(f"{_POPUP} input")).to_have_value("in:EXEC ")


def test_a_node_picked_from_a_search_a_click_opened_is_wired_to_the_drag(page: Page, harness):
    """The click hands the drag to the search, as Shift+A does: Enter places the node and wires it."""
    _open(page, harness)
    before = _node_ids(page)
    outlet = _pin_center(page, "exec@BeginPlayProbe")
    page.mouse.move(outlet["x"], outlet["y"])
    page.mouse.click(outlet["x"], outlet["y"])  # starts the connection
    next_frames(page)
    spot = _spot_with_no_suggestion(page)
    page.mouse.click(spot["x"], spot["y"])
    page.wait_for_selector(_POPUP)
    assert wait_until(page, lambda: _search_focused(page))

    page.keyboard.type("print probe")
    expect(page.locator(_HIGHLIGHTED)).to_have_count(1)
    page.keyboard.press("Enter")

    assert wait_until(page, lambda: len(_node_ids(page)) == len(before) + 1)
    (new_id,) = _node_ids(page) - before
    assert wait_until(page, lambda: any(new_id in edge for edge in _edge_ids(page))), _edge_ids(page)
