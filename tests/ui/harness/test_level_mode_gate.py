"""Browser tests for the level-mode gate on card content.

Drives the ``/graph-level-mode`` harness route: a Group card whose interface
inlet shows a number widget, a Fold Probe card with fold headers, and a card
with a comment and a warning, on a canvas in level mode ``?mode=``. Below
``edit`` card content takes no pointer input except readable elements, which
take it in every mode, and operable elements, which take it in ``operate``.
"""

from __future__ import annotations

import pytest
from playwright.sync_api import Locator, Page

from tests.ui.harness.nav import goto_ready, wait_for_canvas_settled
from tests.ui.harness.probe import attr, box

_PATH = "/graph-level-mode"

pytestmark = pytest.mark.ui


def _open(page: Page, harness, mode: str) -> tuple[str, str]:
    """Open the page in ``mode``; return the Group card's and the Fold Probe card's ids."""
    goto_ready(page, f"{harness}{_PATH}?mode={mode}")
    page.wait_for_selector("[data-node-enterable] .number-drag__center")
    page.wait_for_selector("[data-hw-fold-id]")
    wait_for_canvas_settled(page)
    card_id = attr(page, '[data-testid="level-card-id"]', "data-node")
    fold_id = attr(page, '[data-testid="level-fold-id"]', "data-node")
    return card_id, fold_id


def _centre(locator: Locator, what: str) -> tuple[float, float]:
    locator.scroll_into_view_if_needed()
    found = box(locator, what)
    return found["x"] + found["width"] / 2, found["y"] + found["height"] / 2


def _hit(page: Page, locator: Locator, what: str, test: str) -> bool:
    """Evaluate ``test`` (a JS expression over ``el``) on the element hit at ``locator``'s centre."""
    x, y = _centre(locator, what)
    return page.evaluate(
        f"([x, y]) => {{ const el = document.elementFromPoint(x, y); return !!el && ({test}); }}",
        [x, y],
    )


def _widget(page: Page, card_id: str) -> Locator:
    return page.locator(f'[data-node-id="{card_id}"] .number-drag__center')


def _title(page: Page, card_id: str) -> Locator:
    return page.locator(f'[data-node-id="{card_id}"] .text-h6')


def _badge_card(page: Page) -> str:
    """The id of the card drawing the comment and the diagnostics badge, once both are drawn."""
    page.wait_for_selector(".hw-requires-view.q-btn")
    return attr(page, '[data-testid="level-badge-id"]', "data-node")


def _diagnostics_badge(page: Page, card_id: str) -> Locator:
    return page.locator(f'[data-node-id="{card_id}"] .q-btn.hw-requires-view:has(.q-badge)')


def _log(page: Page) -> str:
    return page.locator('[data-testid="enter-log"]').inner_text()


def _wait_for_enter(page: Page, card_id: str) -> None:
    page.wait_for_function(
        "(nid) => document.querySelector('[data-testid=\"enter-log\"]').innerText === nid",
        arg=card_id,
    )


def test_view_card_content_takes_no_pointer_input(page: Page, harness):
    card_id, _ = _open(page, harness, "view")
    assert _hit(page, _widget(page, card_id), "number widget", "el.closest('.widget-container') === null")


def test_operate_widgets_take_pointer_input(page: Page, harness):
    card_id, _ = _open(page, harness, "operate")
    assert _hit(page, _widget(page, card_id), "number widget", "el.closest('.hw-requires-operate') !== null")


def test_operate_card_text_takes_no_pointer_input(page: Page, harness):
    """The title passes the press to the card: the hit is the slot or the card root."""
    card_id, _ = _open(page, harness, "operate")
    assert _hit(
        page,
        _title(page, card_id),
        "card title",
        f"!el.matches('.ui-node-slot *') && el.closest('[data-node-id]')?.dataset.nodeId === {card_id!r}",
    )


def test_operate_fold_header_toggles(page: Page, harness):
    _, fold_id = _open(page, harness, "operate")
    header = page.locator(f'[data-node-id="{fold_id}"] [data-hw-fold-id]').first
    fold_port = header.get_attribute("data-hw-fold-id")
    was_open = header.get_attribute("data-hw-fold-open")
    assert fold_port is not None and was_open is not None  # noqa: PT018

    x, y = _centre(header, "fold header")
    page.mouse.click(x, y)

    page.wait_for_function(
        """([nid, port, was]) => {
            const h = document.querySelector(`[data-node-id="${nid}"] [data-hw-fold-id="${port}"]`);
            return !!h && h.getAttribute('data-hw-fold-open') !== was;
        }""",
        arg=[fold_id, fold_port, was_open],
    )


def _dblclick_emitting(page: Page, x: float, y: float) -> list[str]:
    """Double-click at ``(x, y)``; return the canvas events it emitted to the server.

    Enter is decided in the browser (``handleDoubleClick``): an Enter that is not emitted
    cannot reach the server, so this needs no wait on the server.
    """
    events = _canvas_events(page)
    page.evaluate(
        "() => { window.__hwDblclick = false; document.addEventListener('dblclick', "
        "() => { window.__hwDblclick = true; }, { once: true }); }"
    )
    page.mouse.dblclick(x, y)
    # The document listener runs after the canvas's; console messages arrive in order,
    # so the fence arriving means every line the double-click logged has.
    page.wait_for_function("() => window.__hwDblclick")
    with page.expect_console_message(lambda msg: msg.text == "hw-fence"):
        page.evaluate("() => console.log('hw-fence')")
    return events


def test_operate_double_click_on_a_widget_does_not_enter(page: Page, harness):
    """The widget takes the double-click; the card's title still enters."""
    card_id, _ = _open(page, harness, "operate")
    x, y = _centre(_widget(page, card_id), "number widget")

    events = _dblclick_emitting(page, x, y)

    assert not [line for line in events if "enterGroup" in line]
    assert _log(page) == ""

    tx, ty = _centre(_title(page, card_id), "card title")
    page.mouse.dblclick(tx, ty)
    _wait_for_enter(page, card_id)


def test_edit_card_content_takes_pointer_input(page: Page, harness):
    card_id, _ = _open(page, harness, "edit")
    assert _hit(page, _widget(page, card_id), "number widget", "el.closest('.widget-container') !== null")


def test_view_diagnostics_badge_opens_its_menu(page: Page, harness):
    _open(page, harness, "view")
    badge = _diagnostics_badge(page, _badge_card(page))
    assert _hit(page, badge, "diagnostics badge", "el.closest('.hw-requires-view') !== null")

    x, y = _centre(badge, "diagnostics badge")
    page.mouse.click(x, y)

    page.get_by_text("Harness warning").wait_for(state="visible")


def _selected(page: Page, node_id: str) -> bool:
    return (
        page.locator(f'[data-node-id="{node_id}"].node-selected, [id="{node_id}"].node-selected').count() > 0
    )


def _wait_selected(page: Page, node_id: str) -> None:
    page.wait_for_function(
        "(nid) => !!document.querySelector("
        '`[id="${nid}"].node-selected, [data-node-id="${nid}"].node-selected`)',
        arg=node_id,
    )


def test_view_click_selects_and_moves_nothing(page: Page, harness):
    card_id, _ = _open(page, harness, "view")
    card = page.locator(f'[data-node-id="{card_id}"]').first
    before = box(card, "group card")
    x, y = _centre(_title(page, card_id), "card title")

    page.mouse.move(x, y)
    page.mouse.down()
    # Past the 5px drag threshold: a press that moves but drags nothing still selects.
    page.mouse.move(x + 12, y + 8, steps=4)
    page.mouse.up()

    _wait_selected(page, card_id)
    after = box(card, "group card")
    assert (after["x"], after["y"]) == (before["x"], before["y"])
    assert page.locator('[data-testid="resize-gadget"]').count() == 0
    assert not page.locator(".hw-selection-toolbar").is_visible()


def _canvas_events(page: Page) -> list[str]:
    """Collect the console lines of every event the canvas emits to the server, from now on."""
    lines: list[str] = []
    page.on("console", lambda msg: lines.append(msg.text) if "Vue→Python Event" in msg.text else None)
    return lines
