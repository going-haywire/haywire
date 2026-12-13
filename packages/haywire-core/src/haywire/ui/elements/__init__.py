"""haywire.ui.elements — Haywire Design System component wrappers.

Import as:

    from haywire.ui import elements as hui

    hui.panel_header(...)
    hui.icon.add
    hui.icon.canvas

The ``icon`` attribute is the ``AppIcon`` class (all attributes are class-level
strings), so ``hui.icon.add`` and ``AppIcon.add`` are identical.
"""

from __future__ import annotations

from haywire.ui.elements.elements import *  # noqa: F403
from haywire.ui.elements.flyout import (  # noqa: F401
    DROPDOWN_ALIGNMENTS,
    DROPDOWN_DIRECTIONS,
    DROPDOWN_PROPS,
    FLYOUT_OPEN_DELAY_S,
    FLYOUT_PROPS,
    FLYOUT_Z,
    DropdownAlign,
    DropdownDirection,
    DropdownIcon,
    FlyoutIcon,
    FlyoutMenu,
    FlyoutSiblings,
    SubmenuRow,
    close_flyout,
    close_siblings_on_open,
    dropdown_props,
    flyout_category,
    menu_item_tooltip,
    open_flyout_group,
    open_on_hover,
)
from haywire.ui.elements.folder_tree import FolderTreeModel, draw_folder_tree, folder_tree  # noqa: F401
from haywire.ui.elements.icons import AppIcon
from haywire.ui.elements.path_fit import FittedPath, fitted_path  # noqa: F401
from haywire.ui.elements.volume_browser import BrowseMode, volume_browser  # noqa: F401

# Module-level alias: hui.icon.add, hui.icon.canvas, etc.
icon = AppIcon

# hui.flyout(icon, tooltip=...) / hui.dropdown(icon, tooltip=...)
# / hui.submenu_row(label, icon=None, enabled=True, closes=True)
# — classes, not @contextmanager generators (see flyout.py for why).
# flyout opens beside its anchor and holds commands; dropdown opens below it
# and holds fields (click-open, no auto-close; closes=True for commands).
flyout = FlyoutIcon
# hui.menu() — a ui.menu drawn with the menu frame of flyouts and context menus.
menu = FlyoutMenu
dropdown = DropdownIcon
submenu_row = SubmenuRow
