"""The account menu — a panel-driven context menu, so access filtering is free."""

from __future__ import annotations

from unittest.mock import MagicMock

from haywire.ui.app.account_menu import AccountMenuProvider


def test_logout_navigates_the_client_to_the_logout_route():
    provider = AccountMenuProvider(context=MagicMock(), session=MagicMock(), panel_registry=MagicMock())
    provider._open_popup = MagicMock()
    ran = []
    provider._run_js = lambda script: ran.append(script)  # type: ignore[method-assign]

    provider.logout()

    assert "/logout" in ran[0]
    # Closing is the row's job (hui.menu_row closes=), not the verb's.
    provider._open_popup.close.assert_not_called()
