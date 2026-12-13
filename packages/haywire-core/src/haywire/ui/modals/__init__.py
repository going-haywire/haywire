"""Reusable modal dialogs built on :class:`haywire.ui.components.popup.Popup`."""

from __future__ import annotations

from .confirm_modal import confirm_modal
from .diff_modal import DiffSection, diff_modal
from .info_modal import info_modal
from .install_progress_modal import (
    LibraryOperationProgressModal,
    PostInstallHints,
    library_operation_progress_modal,
)
from .install_safety_modal import install_safety_modal
from .pick_modal import pick_modal
from .rename_modal import rename_modal
from .restart_affordance import RESTART_COMMAND, restart_affordance
from .text_modal import text_modal
from .upgrade_impact_modal import upgrade_impact_modal
from .volume_browser import BrowseMode, EmptyText, volume_browser

__all__ = [
    "RESTART_COMMAND",
    "BrowseMode",
    "DiffSection",
    "EmptyText",
    "LibraryOperationProgressModal",
    "PostInstallHints",
    "confirm_modal",
    "diff_modal",
    "info_modal",
    "install_safety_modal",
    "library_operation_progress_modal",
    "pick_modal",
    "rename_modal",
    "restart_affordance",
    "text_modal",
    "upgrade_impact_modal",
    "volume_browser",
]
