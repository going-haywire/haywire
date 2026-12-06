# haywire/core/settings/types.py
"""Type aliases for descriptor annotations — purely for IDE hinting.

At runtime these are just str.
"""

from __future__ import annotations

from typing import NamedTuple

Color = str  # hex or rgba string, implies color-picker widget
Icon = str  # material icon name, implies icon-picker widget

# Vector type aliases — stored as list[int] or list[float]
# Each carries component labels and element type as metadata via VecMeta.


class VecMeta(NamedTuple):
    length: int
    element_type: type
    labels: tuple


_VEC_META: dict = {}


class Vec2i(list):
    """A 2D integer vector as a list ``[x, y]``."""


class Vec3i(list):
    """A 3D integer vector as a list ``[x, y, z]``."""


class Vec4i(list):
    """A 4D integer vector as a list ``[w, x, y, z]``."""


class Vec2f(list):
    """A 2D float vector as a list ``[x, y]``."""


class Vec3f(list):
    """A 3D float vector as a list ``[x, y, z]``."""


class Vec4f(list):
    """A 4D float vector as a list ``[w, x, y, z]``."""


_VEC_META[Vec2i] = VecMeta(length=2, element_type=int, labels=("X", "Y"))
_VEC_META[Vec3i] = VecMeta(length=3, element_type=int, labels=("X", "Y", "Z"))
_VEC_META[Vec4i] = VecMeta(length=4, element_type=int, labels=("W", "X", "Y", "Z"))
_VEC_META[Vec2f] = VecMeta(length=2, element_type=float, labels=("X", "Y"))
_VEC_META[Vec3f] = VecMeta(length=3, element_type=float, labels=("X", "Y", "Z"))
_VEC_META[Vec4f] = VecMeta(length=4, element_type=float, labels=("W", "X", "Y", "Z"))


class Mat3(list):
    """A 3x3 matrix as three rows, read ``m[row][col]``."""

    size = 3


class Mat4(list):
    """A 4x4 matrix as four rows, read ``m[row][col]``."""

    size = 4


def get_vec_meta(type_: type) -> VecMeta | None:
    """Return VecMeta if type_ is a vector type, else None."""
    return _VEC_META.get(type_)
