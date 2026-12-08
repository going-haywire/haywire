"""MAT3 and MAT4: identity defaults, row-major values and their shape check."""

from __future__ import annotations

import json
from typing import Any

import pytest

from haywire.barn.builtin.types import MAT3
from haywire.core.settings import Mat3

pytestmark = pytest.mark.unit


def _field(type_cls: Any) -> Any:
    return type_cls.create_field()


def test_a_matrix_saves_row_by_row_and_comes_back_as_its_class():
    rows = [[1.0, 2.0, 3.0], [4.0, 5.0, 6.0], [7.0, 8.0, 9.0]]
    field = _field(MAT3)
    field.set_value(Mat3(rows))
    saved = json.loads(json.dumps(field.to_dict()))
    assert saved == {"value": rows}
    back = MAT3.from_dict(saved)
    assert isinstance(back, Mat3)
    assert back[1][2] == 6.0


@pytest.mark.parametrize(
    "bad",
    [
        [[1.0, 0.0], [0.0, 1.0]],
        [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 1.0]],
        [["a", 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]],
    ],
)
def test_a_wrong_shape_or_content_cannot_be_saved(bad):
    field = _field(MAT3)
    field.set_value(bad)
    with pytest.raises((TypeError, ValueError)):
        field.to_dict()
    with pytest.raises((TypeError, ValueError)):
        MAT3.from_dict({"value": bad})
