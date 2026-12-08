"""Images carry fields: what keeps them, what drops them, and what the file sees."""

from __future__ import annotations

import numpy as np
import pytest

from haybale_image.io.codecs import EncodeOptions, encode_image
from haybale_image.io.formats import Format
from haybale_image.value import ImageMetadata, ImageValue, Layout, convert_layout
from haywire.barn.builtin.types import FLOAT

pytestmark = pytest.mark.unit


def _img() -> ImageValue:
    return ImageValue.from_array(np.zeros((2, 2, 3), np.uint8))


def test_derive_keeps_icc_and_drops_fields():
    src = _img().with_metadata(ImageMetadata(icc=b"x")).stamped("t", 1.5, FLOAT)
    out = src.derive(_img())
    assert out.metadata.icc == b"x"
    assert dict(out.fields) == {}


@pytest.mark.parametrize("layout", [Layout.GRAY, Layout.RGBA])
def test_convert_layout_keeps_fields_and_metadata(layout):
    src = _img().with_metadata(ImageMetadata(icc=b"x")).stamped("t", 1.5, FLOAT)
    out = convert_layout(src, layout)
    assert out.layout is layout
    assert out.fields["t"].value == 1.5
    assert out.metadata.icc == b"x"


def test_fields_do_not_change_the_saved_file():
    img = _img()
    options = EncodeOptions()
    stamped = encode_image(img.stamped("t", 1.5, FLOAT), Format.PNG, options)
    assert stamped == encode_image(img, Format.PNG, options)
