from __future__ import annotations

import pytest

pytestmark = pytest.mark.unit


def test_no_plain_opencv_beside_contrib():
    from importlib.metadata import PackageNotFoundError, version

    # The opencv wheels share one cv2/ package; a plain one installed beside contrib
    # silently replaces it (.insights/project_cv2_distribution_clash.md).
    for name in ("opencv-python", "opencv-python-headless"):
        try:
            found = version(name)
        except PackageNotFoundError:
            continue
        pytest.fail(f"{name} {found} is installed beside opencv-contrib-python")
