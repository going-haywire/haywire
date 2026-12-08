"""Subscription-lifecycle regression for render_settings external sync.

render_settings subscribes the panel to the model and tears the subscription
down via the column's _handle_delete anchor. A panel redraw (content.clear()
then re-render) calls render_settings again on the SAME model, so the
subscribe path must be idempotent and the teardown must remove exactly the
panel callback it added — otherwise an external write fans out to stale,
detached updaters (a leak that grows on every redraw).

These run headless against a NiceGUI Client context (no browser): the invariant
is pure callback bookkeeping on the model, observable on Settings._subscriptions
(callback -> cell adapters).
"""

from __future__ import annotations

from typing import Any, cast

import pytest
from nicegui import Client, ui
from nicegui.page import page as page_deco

from haybale_testing.nodes.testbed.settings_probe import SettingsProbeNode
from haywire.core.settings import SettingsRegistry
from haywire.ui.panel.render_utils import render_settings
from tests.ui.panel.render_ctx import make_render_ctx

pytestmark = pytest.mark.unit


@page_deco("/_render_settings_subscription_test")
def _noop_page() -> None:  # registration target for a headless Client
    pass


@pytest.fixture
def client() -> Client:
    """A headless NiceGUI client whose slot stack render_settings can build into."""
    return Client(cast(Any, _noop_page), request=None)


def _make_bag():
    """Construct the SettingsProbeNode 'example' settings bag on a bare registry."""
    return SettingsProbeNode.example(registry=SettingsRegistry())


def test_redraw_does_not_double_subscribe(client: Client):
    """Re-rendering on the same model (panel redraw) stays at one callback.

    The panel callback is a fresh closure each render, so dedup can't rely on
    identity — it relies on the previous column's _handle_delete having removed
    the old one before the new render runs (the real redraw order). We model
    that: render, tear down, render again -> still exactly one.
    """
    bag = _make_bag()

    with client:
        first = ui.column()
        with first:
            render_settings(make_render_ctx(), bag, route=None)
    assert len(bag._subscriptions) == 1

    # Redraw: the old column is deleted (content.clear()) before re-render.
    # Find and fire the column render_settings built so its anchor unsubscribes.
    built = first.default_slot.children[0]
    built._handle_delete()
    assert bag._subscriptions == {}, "teardown must remove the panel callback"

    with client:
        second = ui.column()
        with second:
            render_settings(make_render_ctx(), bag, route=None)
    assert len(bag._subscriptions) == 1, "redraw must not accumulate callbacks"


def test_teardown_removes_only_panel_callback(client: Client):
    """_handle_delete removes the panel's callback and leaves foreign ones intact."""
    bag = _make_bag()
    foreign_calls: list = []
    foreign = lambda name, value, old: foreign_calls.append(name)  # noqa: E731
    bag._subscribe(foreign)

    with client:
        col = ui.column()
        with col:
            render_settings(make_render_ctx(), bag, route=None)
    built = col.default_slot.children[0]
    assert len(bag._subscriptions) == 2  # foreign + panel

    built._handle_delete()
    assert list(bag._subscriptions) == [foreign], "only the panel callback should be removed"

    # The foreign subscriber still fires after panel teardown.
    bag.example_string = "after-teardown"
    assert foreign_calls == ["example_string"]
