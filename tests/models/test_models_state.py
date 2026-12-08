"""ModelsState: the two volumes and the Hugging Face cache default."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from haybale_models.keys import HF_VOLUME, MODELS_VOLUME
from haybale_models.states.models_state import ModelsState
from haywire.core.volumes import get_volume_store


@pytest.fixture(autouse=True)
def _clean_hf_env(monkeypatch):
    monkeypatch.delenv("HF_HUB_CACHE", raising=False)
    monkeypatch.delenv("HF_HOME", raising=False)


@pytest.fixture
def fresh(monkeypatch, tmp_path):
    """A fresh install: empty temp storage dir and volume store; every state is disabled again."""
    from haywire.core.volumes import VolumeStore, set_volume_store

    storage = tmp_path / "db" / "haybale_models"
    storage.mkdir(parents=True)  # what ``library_storage_dir`` creates
    monkeypatch.setattr("haybale_models.states.models_state.library_storage_dir", lambda _name: storage)
    monkeypatch.setenv("HF_HUB_CACHE", str(tmp_path / "hf"))
    previous = get_volume_store()
    set_volume_store(VolumeStore(tmp_path / "volumes.toml"))
    states: list[ModelsState] = []

    def make() -> ModelsState:
        state = ModelsState()
        states.append(state)
        return state

    yield SimpleNamespace(make=make, storage=storage, tmp=tmp_path)
    for state in states:
        state.on_disable()
    set_volume_store(previous)


def test_on_enable_adds_both_volumes(fresh):
    store = get_volume_store()
    fresh.make().on_enable()
    hf, models = store.entry(HF_VOLUME), store.entry(MODELS_VOLUME)
    assert hf is not None
    assert models is not None
    assert models.location is not None
    assert hf.location == fresh.tmp / "hf"
    assert models.location == fresh.storage / "models"


def test_state_bridges_queue_and_index_to_models_changed(models_env):
    import asyncio
    import threading

    from nicegui import core

    from haybale_models.signals import ModelsChanged

    state = ModelsState()
    emitted: list[object] = []
    state._signal_emit = emitted.append  # type: ignore[method-assign,assignment]
    loop = asyncio.new_event_loop()
    thread = threading.Thread(target=loop.run_forever, daemon=True)
    thread.start()
    previous = core.loop
    core.loop = loop
    try:
        state.queue._notify()
        state.index._notify()
        done = threading.Event()
        loop.call_soon_threadsafe(done.set)
        assert done.wait(10)
    finally:
        core.loop = previous
        loop.call_soon_threadsafe(loop.stop)
        thread.join(10)
    assert len(emitted) == 2
    assert all(isinstance(s, ModelsChanged) for s in emitted)
    assert ModelsChanged.cross_session is True
