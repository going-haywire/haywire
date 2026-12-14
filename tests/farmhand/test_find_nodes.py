"""haybale-marketplace_find_nodes: nodes of installed and available libraries, by node search (#506)."""

from __future__ import annotations

from collections.abc import Iterator

import pytest

from tests.farmhand.conftest import call_tool_json
from tests.marketstall import fake_remote
from tests.marketstall.fake_remote import FACE_MASK, ROW

pytestmark = pytest.mark.integration


def _find(farmhand_call, query: str, **args) -> dict:
    async def scenario(session, init):
        return await session.call_tool("haybale-marketplace_find_nodes", {"query": query, **args})

    return call_tool_json(farmhand_call(scenario))


@pytest.fixture
def remote_in_catalog(farmhand_server, monkeypatch, tmp_path) -> Iterator[list[str]]:
    """haybale-remote in the project's catalog, its index served by the fake repository.

    Yields the URLs requested.
    """
    path = farmhand_server.workspace / ".haywire" / "marketplace.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = {key: value for key, value in ROW.to_dict().items() if isinstance(value, str)}
    path.write_text("[[caches]]\n" + "".join(f'{key} = "{value}"\n' for key, value in fields.items()))
    requested = fake_remote.serve_index(monkeypatch, tmp_path)
    yield requested
    path.unlink()


def test_an_installed_node_comes_with_its_library_and_ports(farmhand_call) -> None:
    result = _find(farmhand_call, "lib:image in:IMAGE")

    assert result["nodes"]
    for node in result["nodes"]:
        assert node["library"] == "haybale-image"
        assert node["installed"] is True
        assert any(port["direction"] == "inlet" and "IMAGE" in port["type"] for port in node["ports"])


def test_an_available_library_is_searched_in_its_index(farmhand_call, remote_in_catalog) -> None:
    result = _find(farmhand_call, "in:IMAGE out:MASK face")

    nodes = {node["registry_key"]: node for node in result["nodes"]}
    face_mask = nodes[FACE_MASK]
    assert face_mask["library"] == "haybale-remote"
    assert face_mask["installed"] is False
    assert {port["id"] for port in face_mask["ports"]} == {"image", "mask"}
    assert face_mask["examples"] == [
        {
            "path": "faces.haywire",
            "label": "Mask the faces",
            "url": "https://github.com/acme/repo/blob/v1.0.0/examples/haybale-remote/faces.haywire",
        }
    ]
    assert fake_remote.BLUR not in nodes  # no MASK outlet


def test_a_lib_token_leaves_an_available_library_unfetched(farmhand_call, remote_in_catalog) -> None:
    """A query narrowed to other libraries costs no request for this one."""
    result = _find(farmhand_call, "lib:image")

    assert result["nodes"]
    assert all(node["library"] == "haybale-image" for node in result["nodes"])
    assert remote_in_catalog == []


def test_an_unreachable_available_library_is_named(
    farmhand_call, remote_in_catalog, monkeypatch, tmp_path
) -> None:
    fake_remote.serve(monkeypatch, tmp_path / "offline", {})

    result = _find(farmhand_call, "lib:remote")

    assert result["unreachable"] == ["haybale-remote"]
    assert result["nodes"] == []
