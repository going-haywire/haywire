"""ModelsEditor: needed / catalog / local / HF sections, Fetch all, admin gating, remove, progress."""

from __future__ import annotations

import hashlib
import json
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest
from nicegui import ui
from nicegui.testing import User
from nicegui.testing.user_simulation import user_simulation

from haybale_graph_editor.states.graph_app_state import GraphAppState
from haybale_models.download import DownloadJob
from haybale_models.editors import models_editor as editor_module
from haybale_models.editors.models_editor import ModelsEditor
from haybale_models.keys import MODELS_VOLUME
from haybale_models.needs import collect_needs
from haybale_models.resolver import resolve
from haybale_models.signals import ModelsChanged
from haybale_models.sources import builtin_sources
from haybale_models.states.models_state import ModelsState
from haybale_models.store.index import ModelIndex
from haybale_models.store.records import FetchRecord, FetchRecords
from haybale_models.value.model_ref import ModelRef
from haywire.core.access import AccessTier
from haywire.core.catalog import CatalogRegistry
from haywire.core.graph.base import BaseGraph
from haywire.core.graph.scheduler import SyncScheduler
from haywire.core.library.identity import LibraryIdentity
from haywire.core.undo.no_op_history_manager import NoOpHistoryManager
from haywire.core.volumes import VolumeStore, volume_location
from tests.conftest import make_node

pytestmark = pytest.mark.unit

DATA = b"weights-weights"
SHA = hashlib.sha256(DATA).hexdigest()
OTHER = b"other-bytes"
OTHER_SHA = hashlib.sha256(OTHER).hexdigest()
KEY = "haybale-alpha:catalog:Sharp"
URL = "https://example.invalid/sharp.pth"
ADDR = "https://example.invalid/files/pasted.pth"


def _doc(name: str, sha: str, url: str) -> dict[str, Any]:
    return {
        "name": name,
        "author": "a",
        "license": "MIT",
        "architecture": "esrgan",
        "scale": 4,
        "tags": [],
        "description": "",
        "resources": [
            {"platform": "pytorch", "type": "pth", "size": 2_400_000, "sha256": sha, "urls": [url]}
        ],
    }


class _Queue:
    def __init__(self) -> None:
        self.job_list: list[DownloadJob] = []
        self.cancelled: list[str] = []
        self.refuse = False
        self.assist: set[str] = set()

    def assistable(self, job_id: str) -> bool:
        return job_id in self.assist

    def jobs(self) -> list[DownloadJob]:
        return list(self.job_list)

    def cancel(self, job_id: str) -> bool:
        if self.refuse:
            return False
        self.cancelled.append(job_id)
        return True


@dataclass
class _Container:
    binding_id: str
    display_name: str
    editor: Any


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


@pytest.fixture
async def user() -> AsyncGenerator[User, None]:
    async with user_simulation() as u:
        yield u


class _Harness:
    def __init__(self, tmp_path: Path, tier: AccessTier) -> None:
        self.tier = tier
        catalog = CatalogRegistry()
        folder = tmp_path / "catalog" / "haybale-alpha"
        folder.mkdir(parents=True)
        (folder / "Sharp.json").write_text(json.dumps(_doc("Sharp", SHA, URL)))
        (folder / "Soft.json").write_text(json.dumps(_doc("Soft", "c" * 64, "https://x.invalid/s.pth")))
        catalog.add_folder(
            str(folder),
            LibraryIdentity(
                label="Alpha", name="haybale-alpha", folder_path=str(folder), module_name="haybale-alpha"
            ),
        )
        self.fetched: list[Any] = []
        self.files_changed: list[bool] = []
        index = ModelIndex()
        self.models = SimpleNamespace(
            index=index,
            records=FetchRecords(tmp_path / "fetched.json"),
            queue=_Queue(),
            catalog=catalog,
            hf_cache=tmp_path / "hf",
            sources=builtin_sources(index, hf_cache=lambda: tmp_path / "hf"),
            fetch=self._fetch,
            needed_reports=lambda: self.reports,
            files_changed=lambda: self.files_changed.append(True),
        )
        self.reports: dict[str, Any] = {}
        self.graphs = GraphAppState()
        self.graphs._signal_emit = lambda signal: None  # type: ignore[method-assign]
        self.ctx = SimpleNamespace(
            data={},
            app_data={ModelsState: self.models, GraphAppState: self.graphs},
            principal="alice",
            can_access=lambda required: self.tier.satisfies(required),
        )
        self.wrapper = MagicMock()
        self.wrapper.redraw.side_effect = self.redraw
        self.editor = ModelsEditor(self.wrapper)
        self.container: ui.element | None = None

    def _fetch(self, specs: list[Any], principal: str | None) -> list[str]:
        self.fetched.extend(specs)
        return []

    def put(self, relative: str, data: bytes) -> Path:
        path = volume_location(MODELS_VOLUME) / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.models.index.scan()
        self.models.index.hash_pending()
        return path

    def mount(self) -> None:
        self.container = ui.column()
        self.redraw()
        thread = self.editor._scan_thread
        assert thread is not None
        thread.join(5)
        self.redraw()

    def redraw(self) -> None:
        assert self.container is not None
        self.container.clear()
        self.editor.draw(cast(Any, self.ctx), self.container)

    def texts(self) -> list[str]:
        assert self.container is not None
        return [el.text for el in self.container.descendants() if isinstance(el, ui.label)]

    def marked(self, mark: str) -> list[ui.element]:
        assert self.container is not None
        return [el for el in self.container.descendants() if mark in el._markers]


@pytest.fixture
def env(models_env: VolumeStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    volume_location(MODELS_VOLUME).mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(editor_module, "list_cache", lambda root: [])

    def make(tier: AccessTier = AccessTier.ADMIN) -> _Harness:
        return _Harness(tmp_path, tier)

    return make


async def _open(user: User, harness: _Harness) -> None:
    @ui.page("/")
    def page() -> None:
        harness.mount()

    await user.open("/")


def _open_graph(harness: _Harness, library_system: Any, value: ModelRef, name: str = "Rig") -> None:
    from haybale_models.nodes.resolve_model import ResolveModelNode

    graph = BaseGraph(filestem=name, validation_scheduler=SyncScheduler())
    wrapper = make_node(graph, ResolveModelNode.class_identity.registry_key, position=(0, 0))
    wrapper.node.ports["model"].set_value(value)
    harness.graphs.register(
        cast(Any, _Container("g1", name, SimpleNamespace(graph=graph, history_manager=NoOpHistoryManager())))
    )


def _report_for(harness: _Harness, binding: str = "g1") -> None:
    graph = harness.graphs.get(binding).editor.graph  # type: ignore[union-attr]
    m = harness.models
    harness.reports[binding] = collect_needs(
        graph,
        lambda ref, pref: resolve(ref, pref, catalog=m.catalog, index=m.index, sources=m.sources),
    )


@pytest.mark.anyio
@pytest.mark.anyio
@pytest.mark.anyio
async def test_download_button_hidden_below_admin(user: User, env: Any) -> None:
    h = env(AccessTier.VIEW)
    await _open(user, h)
    assert h.marked("models-row")
    assert not h.marked("models-download")


@pytest.mark.anyio
async def test_download_enqueues_for_admin_and_rechecks_at_click(user: User, env: Any) -> None:
    h = env()
    await _open(user, h)
    assert len(h.marked("models-download")) == 2
    h.tier = AccessTier.VIEW  # demoted after the draw
    user.find(marker="models-download").click()
    assert h.fetched == []
    h.tier = AccessTier.ADMIN
    user.find(marker="models-download").click()
    assert len(h.fetched) == 1


@pytest.mark.anyio
async def test_remove_confirm_lists_using_graphs_and_deletes(
    user: User, env: Any, library_system: Any
) -> None:
    h = env()
    path = h.put("loose/other.bin", OTHER)
    _open_graph(h, library_system, ModelRef(urls=("https://x.invalid/o.bin",), sha256=OTHER_SHA))
    await _open(user, h)

    user.find(marker="models-remove").click()
    await user.should_see(f"Delete loose/other.bin ({len(OTHER)} B)? Used by: Rig")
    user.find(content="Delete", kind=ui.button).click()

    assert not path.exists()
    assert h.models.index.records() == []


@pytest.mark.anyio
async def test_cancel_icon_follows_a_running_job_that_becomes_unstoppable(user: User, env: Any) -> None:
    h = env()
    job = DownloadJob("dl-1", "Sharp", SHA, 100, (URL,), state="running", done_bytes=4, total_bytes=100)
    h.models.queue.job_list = [job]
    await _open(user, h)
    assert len(h.marked("models-cancel")) == 1

    job.cancellable = False  # the fetch moved to a source that cannot stop
    h.editor._on_models_changed(cast(Any, h.ctx), ModelsChanged())
    assert h.marked("models-cancel") == []

    job.cancellable = True  # and back to one that can
    h.editor._on_models_changed(cast(Any, h.ctx), ModelsChanged())
    assert len(h.marked("models-cancel")) == 1


@pytest.mark.anyio
async def test_remove_never_unlinks_a_symlink_escaping_the_volume(
    user: User, env: Any, tmp_path: Path
) -> None:
    h = env()
    outside = tmp_path / "outside.bin"
    outside.write_bytes(OTHER)
    link = volume_location(MODELS_VOLUME) / "loose" / "link.bin"
    link.parent.mkdir(parents=True)
    link.symlink_to(outside)
    h.models.index.scan()
    h.models.index.hash_pending()
    assert [r.relative for r in h.models.index.records()] == ["loose/link.bin"]
    await _open(user, h)

    user.find(marker="models-remove").click()
    assert user.notify.messages  # the refusal is surfaced, whatever its wording
    assert outside.read_bytes() == OTHER
    assert link.is_symlink()
    assert len(h.models.index.records()) == 1


@pytest.mark.anyio
@pytest.mark.anyio
@pytest.mark.anyio
@pytest.mark.anyio
@pytest.mark.anyio
@pytest.mark.anyio
@pytest.mark.anyio
async def test_downloads_section_lists_non_catalog_jobs_only(user: User, env: Any) -> None:
    h = env()
    h.models.queue.job_list = [
        DownloadJob("dl-1", "pasted", None, None, (ADDR,), state="running", done_bytes=10, total_bytes=100),
        DownloadJob("dl-2", "Sharp", SHA, 100, (URL,), state="running", done_bytes=5, total_bytes=100),
        DownloadJob("dl-3", "broken", None, None, ("https://b.invalid/x",), state="failed", error="boom"),
        DownloadJob("dl-4", "done", None, None, ("https://d.invalid/y",), state="done"),
    ]
    await _open(user, h)

    assert len(h.marked("models-download-row")) == 2
    assert "downloading 10 %" in h.texts()
    assert "failed: boom" in h.texts()
    assert len(h.marked("models-cancel")) == 2  # catalog row + the one active non-catalog job
    h.models.queue.job_list = [j for j in h.models.queue.job_list if j.id != "dl-2"]
    h.redraw()
    assert len(h.marked("models-cancel")) == 1
    user.find(marker="models-cancel").click()
    assert h.models.queue.cancelled == ["dl-1"]

    h.tier = AccessTier.VIEW
    h.redraw()
    assert len(h.marked("models-download-row")) == 2
    assert not h.marked("models-cancel")


@pytest.mark.anyio
async def test_needed_model_line_has_no_action_below_admin(
    user: User, env: Any, library_system: Any
) -> None:
    h = env(AccessTier.VIEW)
    _open_graph(h, library_system, ModelRef(catalog=KEY))
    _report_for(h)
    await _open(user, h)
    assert h.marked("models-needed-model")
    assert not h.marked("models-needed-download")


# =============================================================================
# The filter row: "Show:" toggles and search
# =============================================================================


@pytest.mark.anyio
async def test_catalog_row_of_an_unserved_address_says_so_and_has_no_download(
    user: User, env: Any, tmp_path: Path
) -> None:
    h = env()
    folder = tmp_path / "catalog" / "haybale-alpha"
    (folder / "Demo.json").write_text(json.dumps(_doc("Demo", "e" * 64, "demo://w")))
    h.models.catalog.register_file(
        folder / "Demo.json",
        LibraryIdentity(
            label="Alpha", name="haybale-alpha", folder_path=str(folder), module_name="haybale-alpha"
        ),
    )
    await _open(user, h)

    assert "source unavailable: demo:// not provided" in h.texts()
    assert len(h.marked("models-download")) == 2  # Sharp and Soft only


def _torchhub_entry(h: _Harness, tmp_path: Path, cache: str) -> None:
    folder = tmp_path / "catalog" / "haybale-alpha"
    doc = _doc("Hubbed", "e" * 64, "https://x.invalid/hubbed.pth")
    doc["resources"][0]["cache"] = cache
    (folder / "Hubbed.json").write_text(json.dumps(doc))
    h.models.catalog.register_file(
        folder / "Hubbed.json",
        LibraryIdentity(
            label="Alpha", name="haybale-alpha", folder_path=str(folder), module_name="haybale-alpha"
        ),
    )


def _cached_hubbed(h: _Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, record: bool) -> Path:
    """Put the Hubbed entry's file in the torch hub cache; with *record*, as fetched for that entry."""
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch"))
    checkpoints = tmp_path / "torch" / "hub" / "checkpoints"
    checkpoints.mkdir(parents=True)
    path = checkpoints / "hubbed.pth"
    path.write_bytes(b"w" * 2_400_000)  # the catalog size
    _torchhub_entry(h, tmp_path, "torchhub://hubbed.pth")
    if record:
        source = h.models.sources.lookup("torchhub://hubbed.pth")
        assert source is not None
        root = source.root()
        assert root is not None
        entry = next(e for e in h.models.catalog.entries() if e.name == "Hubbed")
        h.models.records.add(
            FetchRecord(
                source.volume,
                path.relative_to(root).as_posix(),
                "e" * 64,
                entry.class_identity.registry_key,
                "torchhub://hubbed.pth",
            )
        )
    return path


@pytest.mark.anyio
async def test_viewer_cannot_remove_from_a_cache(
    user: User, env: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    h = env(AccessTier.VIEW)
    path = _cached_hubbed(h, tmp_path, monkeypatch, record=True)
    await _open(user, h)
    assert not h.marked("models-remove")

    removal = editor_module._Removal("Hubbed", cache_paths=(path,))
    h.editor._remove(cast(Any, h.ctx), cast(Any, h.models), removal, user._client)
    assert path.exists()
    assert len(h.models.records._records) == 1


def _register(h: _Harness, tmp_path: Path, doc: dict[str, Any]) -> Any:
    folder = tmp_path / "catalog" / "haybale-alpha"
    (folder / f"{doc['name']}.json").write_text(json.dumps(doc))
    h.models.catalog.register_file(
        folder / f"{doc['name']}.json",
        LibraryIdentity(
            label="Alpha", name="haybale-alpha", folder_path=str(folder), module_name="haybale-alpha"
        ),
    )
    return next(e for e in h.models.catalog.entries() if e.name == doc["name"])


async def _confirm_remove(user: User) -> None:
    user.find(marker="models-remove").click()
    await user.should_see("Delete")
    user.find(content="Delete", kind=ui.button).click()


@pytest.mark.anyio
async def test_cache_remove_never_unlinks_outside_the_volume(
    user: User, env: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TORCH_HOME", str(tmp_path / "torch"))
    checkpoints = tmp_path / "torch" / "hub" / "checkpoints"
    checkpoints.mkdir(parents=True)
    outside = tmp_path / "elsewhere.pth"
    outside.write_bytes(b"w" * 2_400_000)
    (checkpoints / "hubbed.pth").symlink_to(outside)
    h = env()
    _torchhub_entry(h, tmp_path, "torchhub://hubbed.pth")
    await _open(user, h)
    removal = editor_module._Removal("Hubbed", cache_paths=(checkpoints / "hubbed.pth", outside))
    h.editor._remove(cast(Any, h.ctx), cast(Any, h.models), removal, user._client)
    assert outside.exists()


def _layout(user: User) -> ui.element:
    assert user.client is not None
    return user.client.layout


def _filter_doc(name: str, **fields: Any) -> dict[str, Any]:
    return {
        **_doc(name, hashlib.sha256(name.encode()).hexdigest(), f"https://x.invalid/{name}.pth"),
        **fields,
    }


def _add_entries(harness: _Harness, tmp_path: Path, *documents: dict[str, Any]) -> None:
    """Replace the catalog by *documents*, in a library of their own."""
    folder = tmp_path / "filter-catalog"
    folder.mkdir(exist_ok=True)
    for document in documents:
        (folder / f"{document['name']}.json").write_text(json.dumps(document))
    catalog = CatalogRegistry()
    catalog.add_folder(
        str(folder),
        LibraryIdentity(
            label="Beta", name="haybale-beta", folder_path=str(folder), module_name="haybale-beta"
        ),
    )
    harness.models.catalog = catalog


def _add_field(user: User, field: str) -> None:
    user.find(marker=f"models-filter-add-{field}").click()


def _select(harness: _Harness, field: str) -> ui.select:
    return cast(ui.select, harness.marked(f"models-select-{field}")[0])


@pytest.mark.anyio
async def test_adding_a_field_never_closes_a_deleted_menu(
    user: User, env: Any, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The row's click redraws the fields, which deletes the menu the row then closes."""
    closed_deleted: list[bool] = []
    real_close = ui.menu.close

    def close(self: ui.menu) -> None:
        closed_deleted.append(self.is_deleted)
        real_close(self)

    monkeypatch.setattr(ui.menu, "close", close)
    h = env()
    _add_entries(h, tmp_path, _filter_doc("Aaa", tags=["anime"]))
    await _open(user, h)
    user.find(marker="models-filters").click()
    _add_field(user, "tags")
    assert h.marked("models-select-tags")
    assert True not in closed_deleted
