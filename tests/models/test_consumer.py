"""Consumer helpers: preference, resolve with warnings, pooled acquire."""

from __future__ import annotations

import hashlib
from types import SimpleNamespace
from typing import Any

import pytest

from haybale_models import consumer
from haybale_models.keys import MODELS_VOLUME
from haybale_models.pool import LoadedModels
from haybale_models.resolver import ModelMissing
from haybale_models.sources import builtin_sources
from haybale_models.store.index import ModelIndex
from haybale_models.value.model_ref import ModelRef
from haywire.core.catalog import ModelFile, Resource
from haywire.core.node.node_wrapper import NodeWrapperState
from haywire.core.volumes import VolumeStore, volume_location

KEY = "lib:catalog:demo"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def res(data: bytes, precision: str) -> Resource:
    return Resource(
        "pytorch", "pth", None, sha(data), (), (ModelFile("", sha(data), None, ()),), None, precision
    )


def make_node(value: Any, prefer: Any = None, hook: Any = None) -> Any:
    port = SimpleNamespace(
        widget_config={"properties": {"prefer": prefer}} if prefer is not None else {},
        get_value=lambda: value,
    )
    wrapper = SimpleNamespace(state=NodeWrapperState(), redraws=0)

    def replace_warnings(kind: str, warnings: Any) -> bool:
        changed = wrapper.state.replace_warnings(kind, warnings)
        if changed:
            wrapper.redraws += 1
        return changed

    wrapper.replace_warnings = replace_warnings
    node = SimpleNamespace(ports={"m": port}, wrapper=wrapper)
    if hook is not None:
        node.model_preference = hook
    return node


@pytest.fixture
def env(models_env: VolumeStore, monkeypatch: pytest.MonkeyPatch) -> Any:
    root = volume_location(MODELS_VOLUME, models_env)
    root.mkdir(parents=True, exist_ok=True)
    index = ModelIndex()
    entry = SimpleNamespace(
        resources=(res(b"half", "fp16"), res(b"full", "fp32")),
        class_identity=SimpleNamespace(registry_key=KEY),
        name="demo",
    )
    catalog = SimpleNamespace(entry=lambda k: entry if k == KEY else None)
    state = SimpleNamespace(
        pool=LoadedModels(),
        index=index,
        catalog=catalog,
        sources=builtin_sources(index, hf_cache=lambda: None),
    )
    monkeypatch.setattr(consumer, "models_state", lambda: state)

    def put(name: str, data: bytes) -> None:
        (root / name).write_bytes(data)
        index.scan()
        index.hash_pending()

    state.put = put
    return state


def test_unpinned_file_ref_warns_and_missing_clears(env: Any) -> None:
    env.put("w.pth", b"w")
    path = volume_location(MODELS_VOLUME) / "w.pth"
    env.index.add(path, sha(b"w"), "https://x/w.pth")
    node = make_node(ModelRef(urls=("https://x/w.pth",)))
    consumer.resolve_port(node, "m")
    assert [w.message for w in node.wrapper.state.warnings] == ["Not pinned — use the pin on the card"]
    node.ports["m"].get_value = lambda: ModelRef(urls=("https://x/none",))
    with pytest.raises(ModelMissing):
        consumer.resolve_port(node, "m")
    assert [w.message for w in node.wrapper.state.warnings] == ["Model missing — Show in Models"]
    node.ports["m"].get_value = lambda: ModelRef.empty()
    with pytest.raises(ModelMissing):
        consumer.resolve_port(node, "m")
    assert node.wrapper.state.warnings == []
