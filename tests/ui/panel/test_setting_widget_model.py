from __future__ import annotations

from haywire.barn.builtin.types import FLOAT
from haywire.ui.panel.setting_widget_model import SettingWidgetModel


def _make_model(initial=1.0):
    """A model bound to its (always-required) shared cell.

    ``on_edit`` is a plain callback collecting calls: the model forwards raw
    values, it never decides write policy (validate/coerce/error-chrome live
    in the caller's closure).
    """
    edits: list = []
    cell = FLOAT.create_field(default_override={"value": initial})
    model = SettingWidgetModel(
        field_id="x",
        widget_config={"properties": {"min": 0.0}},
        cell=cell,
        on_edit=edits.append,
    )
    return model, cell, edits


def test_set_value_forwards_raw_value_to_on_edit_only():
    # Widget -> model writes forward the RAW value to on_edit; the model never
    # writes the cell itself — a raw write would bypass whatever write policy
    # on_edit implements: validate/setattr or set_global/save.
    model, cell, edits = _make_model(1.0)
    model.set_value(3.0)
    assert edits == [3.0]
    assert cell.get_value() == 1.0  # model did NOT write the cell
    assert model.get_value() == 1.0  # display follows the CELL, not the edit


def test_get_value_reads_the_cell_live():
    model, cell, edits = _make_model(1.0)
    # A write into the shared cell (descriptor setattr, registry write-through,
    # edge drive) is what get_value() reflects — never on_edit's doing.
    cell.set_value(7.0)
    assert model.get_value() == 7.0
    assert edits == []
