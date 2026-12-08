from __future__ import annotations

from typing import Any

import pytest

from haywire.core.volumes import VolumePath

pytestmark = pytest.mark.integration


def _types(library_system):
    reg = library_system.get_type_registry()
    return (
        reg.get_type_class("haywire-core:type:PATH"),
        reg.get_type_class("haywire-core:type:FILE_PATH"),
        reg.get_type_class("haywire-core:type:FOLDER_PATH"),
    )


def test_round_trip_keeps_relative_verbatim(library_system):
    path_cls, file_cls, folder_cls = _types(library_system)
    vp = VolumePath("models", "a\\b/../c.png")
    for cls in (path_cls, file_cls, folder_cls):
        data = cls(vp).to_dict()
        assert data == {"value": {"volume": "models", "relative": "a\\b/../c.png"}}
        assert cls.from_dict(data) == vp


def _port(path_type: Any) -> Any:
    from haywire.core.types.enums import PortType
    from haywire.core.types.port import DataPort

    return DataPort(
        registry_id="p",
        registry_key=path_type.class_identity.registry_key,
        label="P",
        id="p",
        type_cls=path_type,
        port_type=PortType.INLET,
    )


@pytest.mark.parametrize(
    "written",
    [
        {"volume": "user:volume:scans", "relative": "a/b.png"},
        {"value": {"volume": "user:volume:scans", "relative": "a/b.png"}},
        VolumePath("user:volume:scans", "a/b.png"),
    ],
)
def test_a_written_dict_is_stored_as_a_volume_path(library_system, written):
    path_cls, file_cls, folder_cls = _types(library_system)
    for cls in (path_cls, file_cls, folder_cls):
        port = _port(cls)
        port.set_value(written)
        assert port.get_value() == VolumePath("user:volume:scans", "a/b.png")
        assert port.data.to_dict()["value"] == {"volume": "user:volume:scans", "relative": "a/b.png"}
