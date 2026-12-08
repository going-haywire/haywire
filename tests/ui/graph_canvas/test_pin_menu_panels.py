"""Tests for the PinMenu identity panels (Type / Widget).

Both rows are ungated navigation: they resolve a registry key and publish
``RevealComponentSource``. ``poll`` is the load-bearing half — a row that
polls true without a resolvable key would render a dead entry, and the
widget row must vanish entirely on a port that has no widget.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from haybale_graph_editor.panels.graph.menu.port.port import (
    DetachSettingMenuPanel,
    HidePinMenuPanel,
    PinEditMenuPanel,
    PinShowWidgetMenuPanel,
    PortShowWidgetStrategyPanel,
    PortTypeMenuPanel,
    PortWidgetMenuPanel,
)
from haywire.core.session.context import SessionContext
from haywire.core.types.enums import PortOrigin


def _ctx(port: Any) -> SessionContext:
    """A SessionContext whose EditState lookup yields a stub holding *port*.

    Mirrors ``test_session_context_menu_provider._make_provider``: the data
    namespace is stubbed so the lookup resolves regardless of the EditState
    class identity, which differs across a library hot-reload.
    """
    edit_stub = SimpleNamespace(active_port=port, active_node=None)
    fake_data = MagicMock()
    fake_data.__getitem__.return_value = edit_stub
    ctx = SessionContext(session_id="t", app=MagicMock())
    ctx.data = fake_data
    ctx.session = MagicMock()
    return ctx


class _Identity:
    def __init__(self, registry_key: str, label: str = "") -> None:
        self.registry_key = registry_key
        self.label = label


def _port(
    *,
    stored_type: Any = None,
    widget_key: str | None = None,
    promoted: bool = False,
    origin: PortOrigin | None = None,
) -> Any:
    """A port stub. ``origin`` defaults to what ``promoted`` implies."""
    if origin is None:
        origin = PortOrigin.PROMOTED if promoted else PortOrigin.DECLARED
    return SimpleNamespace(
        id="value",
        stored_type=stored_type,
        widget_key=widget_key,
        promoted=origin is PortOrigin.PROMOTED,
        origin=origin,
        is_user_removable=lambda: origin is not PortOrigin.DECLARED,
        is_fold=False,
    )


def _typed(registry_key: str = "core:vec3", label: str = "Vec3") -> type:
    """A stand-in IType carrying the class_identity registration stamps on."""
    return cast(type, type("Vec3", (), {"class_identity": _Identity(registry_key, label)}))


# ---------------------------------------------------------------------------
# Type row
# ---------------------------------------------------------------------------


def test_type_row_polls_true_for_a_registered_type():
    assert PortTypeMenuPanel.poll(_ctx(_port(stored_type=_typed()))) is True


def test_type_row_polls_false_for_an_unregistered_type():
    """An unregistered class (test double, generated type) has no
    class_identity, so there is no key to open — draw no row rather than a
    dead one.
    """
    bare = cast(type, type("Bare", (), {}))
    assert PortTypeMenuPanel.poll(_ctx(_port(stored_type=bare))) is False


# ---------------------------------------------------------------------------
# Widget row
# ---------------------------------------------------------------------------


def test_widget_row_polls_false_when_the_port_has_no_widget():
    """An outlet, or an inlet whose type carries no editor."""
    assert PortWidgetMenuPanel.poll(_ctx(_port(widget_key=None))) is False


def test_widget_row_polls_false_for_an_uninstalled_widget_key():
    """widget_key is resolved through the registry, never trusted: a key
    naming a widget that isn't installed resolves to None.
    """
    assert PortWidgetMenuPanel.poll(_ctx(_port(widget_key="nope:widget:missing"))) is False


def test_widget_row_polls_true_for_a_registered_widget(monkeypatch: pytest.MonkeyPatch):
    from haywire.ui.widget import globals as widget_globals

    widget_cls = type("NumberWidget", (), {"class_identity": _Identity("core:widget:number", "Number")})
    monkeypatch.setitem(widget_globals.WIDGET_REGISTRY, "core:widget:number", cast(Any, widget_cls))

    assert PortWidgetMenuPanel.poll(_ctx(_port(widget_key="core:widget:number"))) is True


# ---------------------------------------------------------------------------
# Detach (unchanged behaviour, re-checked after the reorder)
# ---------------------------------------------------------------------------


def test_detach_polls_on_any_user_created_port():
    """Both kinds of user-added pin offer the row; an author-declared one does not."""
    assert DetachSettingMenuPanel.poll(_ctx(_port(origin=PortOrigin.PROMOTED))) is True
    assert DetachSettingMenuPanel.poll(_ctx(_port(origin=PortOrigin.RESOLVED))) is True
    assert DetachSettingMenuPanel.poll(_ctx(_port(origin=PortOrigin.DECLARED))) is False


# ---------------------------------------------------------------------------
# Reveal
# ---------------------------------------------------------------------------


def test_edit_row_polls_on_what_its_body_will_hold():
    """A submenu whose body would be empty must not draw its anchor: a
    ``hui.submenu_row`` with nothing inside greys itself retroactively, which
    reads as a broken command rather than an absent one.
    """
    assert PinEditMenuPanel.poll(_ctx(_port(stored_type=_typed()))) is True
    assert PinEditMenuPanel.poll(_ctx(_port())) is False
    assert PinEditMenuPanel.poll(_ctx(None)) is False


# ---------------------------------------------------------------------------
# Show widget (promoted-port widget visibility)
# ---------------------------------------------------------------------------


def _promoted_port(strategy: Any) -> Any:
    port = _port(promoted=True)
    port.show_widget = strategy
    return port


def test_show_widget_row_polls_only_on_a_promoted_port():
    """An author-declared port's visibility stays the author's decision
    (ADR 0003); only a promoted port's strategy is the user's to set.
    """
    from haywire.core.types.enums import ShowWidgetStrategy

    assert PinShowWidgetMenuPanel.poll(_ctx(_promoted_port(ShowWidgetStrategy.NEVER))) is True
    assert PinShowWidgetMenuPanel.poll(_ctx(_port(promoted=False))) is False
    assert PinShowWidgetMenuPanel.poll(_ctx(None)) is False


def test_strategy_panel_offers_every_strategy_exactly_once():
    """A menu that cannot represent a state the field holds would show no
    selection on a port already in that state.
    """
    from haywire.core.types.enums import ShowWidgetStrategy

    offered = [strategy for strategy, _label in PortShowWidgetStrategyPanel._CHOICES]
    assert set(offered) == set(ShowWidgetStrategy)
    assert len(offered) == len(ShowWidgetStrategy)


# ---------------------------------------------------------------------------
# Value verbs — Reset / Set to none
# ---------------------------------------------------------------------------
#
# Both live on the pin because a promoted pin is where the field IS once its
# widget is on the card: a value typed there should not need the Properties
# panel to undo. The graph-backed half of these (a real bag behind a real
# promoted port) lives in tests/core/node/test_pin_menu_value_verbs.py, where
# the library-system graph fixture is in scope.


def test_value_verbs_poll_false_on_an_unpromoted_pin():
    from haybale_graph_editor.panels.graph.menu.port.port import (
        ClearSettingMenuPanel,
        ResetSettingMenuPanel,
    )

    ctx = _ctx(_port())
    assert ResetSettingMenuPanel.poll(ctx) is False
    assert ClearSettingMenuPanel.poll(ctx) is False


# ---------------------------------------------------------------------------
# Hide pin row
# ---------------------------------------------------------------------------


def test_hide_pin_polls_on_any_pin_but_a_promoted_one():
    assert HidePinMenuPanel.poll(_ctx(_port())) is True
    assert HidePinMenuPanel.poll(_ctx(_port(origin=PortOrigin.RESOLVED))) is True
    assert HidePinMenuPanel.poll(_ctx(_port(promoted=True))) is False
    assert HidePinMenuPanel.poll(_ctx(None)) is False
