from __future__ import annotations

import numpy as np
import pytest

from haybale_image.value import ImageMetadata, ImageValue, Layout, convert_layout

torch = pytest.importorskip("torch")

pytestmark = pytest.mark.unit


def _t(a, dtype=np.uint8, **kw):
    a = np.asarray(a, dtype)
    a = a[None] if a.ndim == 2 else np.moveaxis(a, 2, 0)
    return ImageValue.from_tensor(torch.from_numpy(np.ascontiguousarray(a)), **kw)


def rgb(data=(((1, 2, 3),),), **kw):
    return _t(data, **kw)


def test_keeps_storage_and_metadata():
    img = _t(np.full((2, 2, 3), 0.5), np.float16, source_depth=16, metadata=ImageMetadata(icc=b"i"))
    out = convert_layout(img, Layout.GRAY)
    assert out.source_depth == 16
    assert out.metadata.icc == b"i"
    assert out.residency == "cpu"
    assert out.tensor("cpu", torch.float16).dtype == torch.float16


@pytest.mark.parametrize("src", list(Layout))
@pytest.mark.parametrize("dst", list(Layout))
def test_empty_tensor_converts(src, dst):
    channels = {Layout.GRAY: 1, Layout.RGB: 3, Layout.RGBA: 4}[src]
    img = ImageValue.from_tensor(torch.zeros((channels, 0, 0), dtype=torch.uint8))
    out = convert_layout(img, dst)
    assert out.layout is dst
    assert out.is_empty
