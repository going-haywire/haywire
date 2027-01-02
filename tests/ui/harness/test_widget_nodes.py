"""Widget nodes on a stage in level mode operate, driven through a real browser.

The ``/graph-widget-nodes`` route puts a Float Slider and a Menu on a stage canvas
and wires the slider into a Float Number off stage. Polled echoes show what the
number's inlet and the menu's outlet hold, so these assert what reached the model.
"""

from __future__ import annotations

import json
import re

import pytest
from playwright.sync_api import Page, WebSocketRoute, expect

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled, wait_until

_PATH = "/graph-widget-nodes"

pytestmark = pytest.mark.ui


def _open(page: Page, harness, mode: str = "operate") -> None:
    goto_ready(page, f"{harness}{_PATH}?mode={mode}")
    page.wait_for_selector(".ui-node-slot")
    wait_for_canvas_settled(page)
    # Fit-to-content zooms out as the stage fills; measure at zoom 1, the top-left in view.
    page.evaluate(
        """() => {
            const c = document.querySelector('.zoom-pan-container')._zoomPanControls;
            c.setZoom(1); c.setPan(0, 0);
        }"""
    )
    wait_for_canvas_settled(page)


def _card(page: Page, name: str):
    node_id = page.locator(f'[data-testid="{name}-node-id"]').get_attribute("data-node")
    return page.locator(f'[id="{node_id}"]')


def _drag_slider_to_its_end(page: Page) -> None:
    slider = _card(page, "slider").locator(".q-slider").first
    expect(slider).to_be_visible()
    box = slider.bounding_box()
    assert box is not None
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 2, y)
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] + 20, y, steps=8)
    page.mouse.up()


def test_an_operator_drives_a_slider_on_a_locked_stage(page: Page, harness):
    _open(page, harness)
    _drag_slider_to_its_end(page)
    expect(page.locator('[data-testid="echo-downstream"]')).to_have_text("1.0")


class _HeldServer:
    """The page's socket, with the server's messages held on request until the test delivers them."""

    def __init__(self, page: Page) -> None:
        self.holding = False
        self.held: list[str] = []
        self._client: WebSocketRoute | None = None
        page.route_web_socket(re.compile(r"/socket\.io/"), self._route)

    def _route(self, client: WebSocketRoute) -> None:
        server = client.connect_to_server()
        self._client = client
        client.on_message(server.send)
        server.on_message(self._from_server)

    def _from_server(self, message: str | bytes) -> None:
        if self.holding and isinstance(message, str):
            self.held.append(message)
        else:
            assert self._client is not None
            self._client.send(message)

    def deliver(self, count: int) -> None:
        assert self._client is not None
        for message in self.held[:count]:
            self._client.send(message)
        del self.held[:count]

    def downstream_texts(self, count: int | None = None) -> list[str]:
        """The echo-downstream texts the first *count* held messages carry (all by default), in order."""
        texts = []
        for message in self.held[:count]:
            # A socket.io event is "42" and a JSON list: ["update", {element id: element}].
            if not message.startswith("42"):
                continue
            name, *args = json.loads(message[2:])
            if name != "update":
                continue
            for element in args[0].values():
                testid = element.get("props", {}).get("data-testid") if isinstance(element, dict) else None
                if testid == "echo-downstream":
                    texts.append(element["text"])
        return texts


def test_an_older_value_arriving_before_the_release_leaves_the_release_value(page: Page, harness):
    """#167: QSlider shows each value the server sends, even mid-drag, and commits what it shows.

    The server's messages are held from the press on. Those sent while the pointer
    rested mid-way reach the browser only after it reached the end, still before the
    release, as a slow connection delivers them. Before the fix they carried an echo
    of the mid-way value, and the release committed it.
    """
    socket = _HeldServer(page)
    _open(page, harness)
    slider = _card(page, "slider").locator(".q-slider").first
    expect(slider).to_be_visible()
    box = slider.bounding_box()
    assert box is not None
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + 2, y)
    socket.holding = True
    page.mouse.down()
    page.mouse.move(box["x"] + box["width"] / 2, y, steps=4)
    midway = float(slider.locator(".q-slider__text").inner_text())
    assert 0.1 < midway < 0.9, midway
    # Everything the server sends about the mid-way value is held once the inlet shows it.
    assert wait_until(page, lambda: midway in [float(text) for text in socket.downstream_texts()]), (
        f"the server never sent the mid-way value {midway} to the inlet"
    )
    sent_midway = len(socket.held)
    last_text = socket.downstream_texts(sent_midway)[-1]
    page.mouse.move(box["x"] + box["width"] + 20, y, steps=4)
    socket.deliver(sent_midway)
    # Messages apply in order: the last delivered inlet text on the page means all of them did.
    expect(page.locator('[data-testid="echo-downstream"]')).to_have_text(last_text)
    page.mouse.up()
    socket.holding = False
    socket.deliver(len(socket.held))
    page.locator('[data-testid="read-downstream-button"]').click()
    expect(page.locator('[data-testid="read-downstream"]')).to_have_text("1.0")


def test_a_drag_that_ends_where_it_began_commits_that_value(page: Page, harness):
    """QSlider sends no ``change`` when a drag ends on its start value; the throttled updates commit it.

    Before the fix the inlet took the slider's server-side value at each step, one
    throttle window behind the pointer: it missed the value a drag rested on, and
    the one a drag ended on without a ``change``.
    """
    _open(page, harness)
    slider = _card(page, "slider").locator(".q-slider").first
    expect(slider).to_be_visible()
    box = slider.bounding_box()
    assert box is not None
    y = box["y"] + box["height"] / 2
    text = slider.locator(".q-slider__text")
    downstream = page.locator('[data-testid="echo-downstream"]')
    press_x = box["x"] + box["width"] / 4
    page.mouse.move(press_x, y)
    page.mouse.down()
    start = text.inner_text()
    page.mouse.move(box["x"] + box["width"] * 3 / 4, y)
    # The inlet leaves the start value first, so the one it ends on is a write of the drag's end.
    expect(downstream).to_have_text(repr(float(text.inner_text())))
    page.mouse.move(box["x"] + box["width"] / 2, y)
    # One pixel off the press point: Quasar's pan drops a move back onto it; the value reads x only.
    page.mouse.move(press_x, y + 1)
    expect(text).to_have_text(start)
    page.mouse.up()
    expect(downstream).to_have_text(repr(float(start)))


def test_another_writer_moves_the_slider_after_a_drag(page: Page, harness):
    """The browser keeps the value it reported (no loopback); a value it did not report still reaches it."""
    _open(page, harness)
    _drag_slider_to_its_end(page)
    expect(page.locator('[data-testid="echo-downstream"]')).to_have_text("1.0")
    page.locator('[data-testid="set-slider"]').click()
    label = _card(page, "slider").locator(".q-slider .q-slider__text").first
    expect(label).to_have_text("0.25")


def test_the_stage_shows_label_left_of_the_control(page: Page, harness):
    _open(page, harness)
    card = _card(page, "slider")
    label = card.locator("[data-widget-node-label]").bounding_box()
    control = card.locator(".q-slider").first.bounding_box()
    assert label is not None
    assert control is not None
    assert label["x"] + label["width"] <= control["x"]
    assert label["y"] < control["y"] + control["height"]
    assert control["y"] < label["y"] + label["height"]


def test_the_stage_card_has_no_pins(page: Page, harness):
    _open(page, harness)
    expect(_card(page, "slider").locator(".connection-pin")).to_have_count(0)


def test_a_menu_pick_on_stage_sends_the_item(page: Page, harness):
    _open(page, harness)
    _card(page, "menu").locator(".q-select").first.click()
    page.get_by_role("option", name="Two").click()
    expect(page.locator('[data-testid="echo-menu"]')).to_have_text("Two")


def _box(locator) -> dict:
    box = locator.bounding_box()
    assert box is not None
    return box


def test_a_tall_card_centres_label_and_control_vertically(page: Page, harness):
    _open(page, harness)
    card = _card(page, "slider")
    slot = _box(card.locator(".ui-node-slot").first)
    label = _box(card.locator("[data-widget-node-label]"))
    control = _box(card.locator(".q-slider").first)
    middle = slot["y"] + slot["height"] / 2
    assert slot["height"] >= 110, slot
    assert abs(label["y"] + label["height"] / 2 - middle) < 6
    assert abs(control["y"] + control["height"] / 2 - middle) < 10


def test_a_wide_card_gives_the_control_the_extra_width(page: Page, harness):
    # The settings panel's rule (app/shell.py): from 320px the label is 9rem.
    _open(page, harness)
    card = _card(page, "slider")
    label = _box(card.locator("[data-widget-node-label]"))
    control = _box(card.locator(".hw-requires-operate").first)
    root_px = page.evaluate("() => parseFloat(getComputedStyle(document.documentElement).fontSize)")
    slot = _box(card.locator(".ui-node-slot").first)
    assert abs(label["width"] - 9 * root_px) < 2
    assert control["width"] > label["width"]
    assert label["width"] + control["width"] > slot["width"] - 12, "the control takes the rest"


def test_a_narrow_card_splits_label_and_control_evenly(page: Page, harness):
    _open(page, harness)
    card = _card(page, "narrow")
    label = _box(card.locator("[data-widget-node-label]"))
    control = _box(card.locator(".hw-requires-operate").first)
    assert abs(label["width"] - control["width"]) < 4


def test_fields_render_at_the_compact_height(page: Page, harness):
    _open(page, harness)
    field = _box(_card(page, "menu").locator(".q-field__control").first)
    height = page.evaluate(
        "() => parseFloat(getComputedStyle(document.documentElement)"
        ".getPropertyValue('--hw-compact-field-h'))"
    )
    assert abs(field["height"] - height) < 1


def test_an_auto_sized_card_keeps_its_floor(page: Page, harness):
    # A size container ignores its content's width; the card's own floor holds it open.
    _open(page, harness)
    card = _card(page, "menu")
    assert _box(card.locator(".ui-node-slot").first)["width"] >= 180
    assert _box(card.locator(".hw-requires-operate").first)["width"] > 40


def test_a_label_above_sits_over_its_control(page: Page, harness):
    _open(page, harness)
    card = _card(page, "styled")
    label = _box(card.locator("[data-widget-node-label]"))
    control = _box(card.locator(".q-slider").first)
    assert label["y"] + label["height"] <= control["y"] + 1
    assert label["width"] > 300
    assert control["width"] > 300


def test_a_max_label_width_caps_the_label(page: Page, harness):
    _open(page, harness)
    wide = _card(page, "capped")
    label = _box(wide.locator("[data-widget-node-label]"))
    control = _box(wide.locator(".hw-requires-operate").first)
    assert abs(label["width"] - 80) < 2
    assert control["width"] > 250

    narrow = _card(page, "capped_narrow")
    label = _box(narrow.locator("[data-widget-node-label]"))
    control = _box(narrow.locator(".hw-requires-operate").first)
    assert abs(label["width"] - control["width"]) < 4


def _press_and_drag(page: Page, locator, dx: float) -> None:
    locator.scroll_into_view_if_needed()
    box = _box(locator)
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx, y, steps=8)
    page.mouse.up()


def test_an_edit_widget_keeps_its_press_in_edit(page: Page, harness):
    _open(page, harness, "edit")
    card = _card(page, "locked")
    expect(card.locator(".q-slider.hw-requires-edit")).to_have_count(1)
    card.scroll_into_view_if_needed()
    before = _box(card)

    _press_and_drag(page, card.locator(".q-slider").first, 60)
    # Nothing to wait for when nothing should happen: the wait gives a wrong card drag time to show.
    page.wait_for_timeout(300)

    after = _box(card)
    assert (after["x"], after["y"]) == (before["x"], before["y"]), "the press dragged the card"


def test_the_label_of_a_widget_node_drags_the_card_in_edit(page: Page, harness):
    _open(page, harness, "edit")
    card = _card(page, "locked")
    card.scroll_into_view_if_needed()
    before = _box(card)

    _press_and_drag(page, card.locator("[data-widget-node-label]"), 60)

    page.wait_for_function(
        "([id, x]) => document.getElementById(id).getBoundingClientRect().x > x + 30",
        arg=[card.get_attribute("id"), before["x"]],
    )
