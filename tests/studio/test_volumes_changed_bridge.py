"""The studio bridges the ambient volume store to ``VolumesChanged`` in every session."""

from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

import pytest

from haywire.core.di.context import get_settings_registry
from haywire.core.errors.ledger import get_error_ledger
from haywire.core.farmhand.activity import get_activity_tracker
from haywire.core.signals import SignalDispatcher, SignalPeer, VolumesChanged
from haywire.core.volumes import VolumeStore, ensure_volume, set_volume_store
from haywire.core.volumes.settings import EXAMPLES_LOCATION_KEY
from haywire_studio.app import HaywireApp

pytestmark = pytest.mark.unit


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
def store(tmp_path: Path):
    s = VolumeStore(tmp_path / "volumes.toml")
    set_volume_store(s)
    yield s
    set_volume_store(None)


@pytest.fixture
async def bridged(store: VolumeStore):
    """Run ``_wire_store_broadcasts`` on a stand-in app holding a dispatcher with two sessions."""
    dispatcher = SignalDispatcher()
    received: dict[str, list[VolumesChanged]] = {"a": [], "b": []}
    for name in received:
        SignalPeer(dispatcher).subscribe(VolumesChanged, received[name].append)
    app = SimpleNamespace(signal_dispatcher=dispatcher)
    HaywireApp._wire_store_broadcasts(cast(Any, app))
    yield received
    get_error_ledger().remove_listener(app._error_ledger_listener)
    get_activity_tracker().remove_listener(app._activity_tracker_listener)
    store.remove_listener(app._volume_store_listener)
    get_settings_registry().unsubscribe(EXAMPLES_LOCATION_KEY, app._examples_location_listener)


@pytest.mark.anyio
async def test_a_write_reaches_every_session(bridged, store: VolumeStore, tmp_path: Path) -> None:
    store.add("user:volume:scans", label="Scans", description="", location=tmp_path)
    await asyncio.sleep(0)  # the bridge hops onto the loop
    assert len(bridged["a"]) == 1
    assert len(bridged["b"]) == 1


@pytest.mark.anyio
async def test_ensure_volume_from_another_thread_reaches_every_session(bridged, tmp_path: Path) -> None:
    await asyncio.to_thread(
        ensure_volume, "haybale-models:volume:models", label="Models", description="", location=tmp_path
    )
    await asyncio.sleep(0)
    assert len(bridged["a"]) == 1
    assert len(bridged["b"]) == 1


@pytest.mark.anyio
async def test_moving_the_examples_volume_reaches_every_session(bridged, tmp_path: Path) -> None:
    """The Examples volume's location is a setting, not a volume store entry: its change is bridged too."""
    registry = get_settings_registry()
    registry.set_global(EXAMPLES_LOCATION_KEY, str(tmp_path / "shared"))
    try:
        await asyncio.sleep(0)
        assert len(bridged["a"]) == 1
        assert len(bridged["b"]) == 1
    finally:
        registry.reset_global(EXAMPLES_LOCATION_KEY)
