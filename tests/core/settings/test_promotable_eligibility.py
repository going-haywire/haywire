# tests/core/settings/test_promotable_eligibility.py
"""promotable= eligibility:

- Promotable Flag enum semantics and the setting() kwarg (this task)
- eligible_promotion_directions() matrix, promote_setting guard, and the
  promote guard (added in Task 3 of the merged plan)
- the Setting-row menu consumes the same helper (tests/ui/panel/test_promoted_row_state.py)
"""

from __future__ import annotations

import pytest

from haywire.barn.builtin.types import FLOAT
from haywire.core.errors import Refusal
from haywire.core.settings import Promotable, setting


@pytest.mark.unit
class TestEligibleDirections:
    """The eligibility matrix: purely declared promotable= (no read_only override)."""

    def _dirs(self, **kwargs):
        from haywire.core.node.promotion import eligible_promotion_directions

        return eligible_promotion_directions(setting(0.5, type_=FLOAT, **kwargs))

    def test_none_yields_empty(self):
        assert self._dirs(promotable=Promotable.NONE) == ()

    def test_input_is_inlet_and_config(self):
        from haywire.core.types.enums import PortType

        assert self._dirs(promotable=Promotable.INPUT) == (PortType.INLET, PortType.CONFIG)

    def test_default_plain_field_all_three_directions(self):
        from haywire.core.types.enums import PortType

        assert self._dirs() == (PortType.INLET, PortType.OUTLET, PortType.CONFIG)


@pytest.mark.integration
class TestPromoteGuard:
    """promote_setting raises for ineligible promotions (interactive OR load-time)."""

    def test_promote_none_field_raises(self, make_node_with_setting):
        from haywire.core.node.promotion import promote_setting
        from haywire.core.types.enums import PortType

        node = make_node_with_setting(accessor="filter", field="threshold")
        # Stamp this instance's descriptor NONE (fresh bag class per fixture — no leak).
        type(node.filter).__dict__["threshold"]._promotable = Promotable.NONE
        for direction in (PortType.INLET, PortType.OUTLET):
            with pytest.raises(Refusal):
                promote_setting(node, "filter", "threshold", direction)
        pid = type(node.filter).__dict__["threshold"].storage_key
        assert pid not in node.ports

    def test_promote_outlet_only_field_to_inlet_raises(self, make_node_with_setting):
        from haywire.core.node.promotion import promote_setting
        from haywire.core.types.enums import PortType

        node = make_node_with_setting(accessor="filter", field="threshold")
        type(node.filter).__dict__["threshold"]._promotable = Promotable.OUTLET
        with pytest.raises(Refusal):
            promote_setting(node, "filter", "threshold", PortType.INLET)
        promote_setting(node, "filter", "threshold", PortType.OUTLET)  # allowed
