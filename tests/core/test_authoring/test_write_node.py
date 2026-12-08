"""Writing a planned node, and waiting for the registry's answer.

The file watcher is never started here. The tests play its part by handing a
``FileChangeEvent`` to a real ``NodeRegistry``, from a worker thread as the
watcher does, so the registration path under test is the shipped one.
"""

from __future__ import annotations

import asyncio
import re
import threading
import time
from pathlib import Path

import pytest

from haywire.core.authoring import (
    NodeFields,
    RegistrationWatch,
    plan_node,
    write_node,
)
from haywire.core.errors.ledger import ErrorLedger
from haywire.core.library.haybale_toml import read_haybale_toml, union_linked_libraries
from haywire.core.node.registry import NodeRegistry
from haywire.core.registry.base import FileChangeEvent, FileEventType

from .conftest import BROKEN, FakeLibraries

pytestmark = [pytest.mark.unit, pytest.mark.core]


def _fields(class_name="BlurNode") -> NodeFields:
    return NodeFields(label="Blur", class_name=class_name, menu="mine", search_tags=[], description="")


def _event(path: Path, identity, event_type=FileEventType.CREATED) -> FileChangeEvent:
    return FileChangeEvent(
        file_path=str(path), event_type=event_type, library_identity=identity, timestamp=time.time()
    )


def _dispatch_later(registry: NodeRegistry, event: FileChangeEvent) -> threading.Thread:
    """Deliver ``event`` from another thread, as the watcher's debounce timer would."""
    thread = threading.Thread(target=registry.event_dispatcher, args=(event,))
    thread.start()
    return thread


@pytest.fixture
def src_libraries(dst_identity) -> FakeLibraries:
    """Installed libraries in which ``haybale_src`` is a registered haywire library."""
    return FakeLibraries(dst_identity, dists={"src": "haybale-src"})


# ── the write ────────────────────────────────────────────────────────────────


def test_the_write_puts_the_planned_source_on_disk(src_modules, target, libraries, dst_library):
    single, _multi = src_modules
    plan = plan_node(single.SingleNode, _fields(), target, libraries)

    path = write_node(plan, dst_library)

    assert path == plan.path
    assert path.read_text(encoding="utf-8") == plan.source


def test_a_refused_plan_is_never_written(src_modules, target, libraries, dst_library):
    single, _multi = src_modules
    plan = plan_node(single.SingleNode, _fields(class_name="1Bad"), target, libraries)
    with pytest.raises(ValueError, match=re.escape(str(plan.refusal))):
        write_node(plan, dst_library)


def test_a_file_that_appeared_since_the_plan_is_not_overwritten(src_modules, target, libraries, dst_library):
    single, _multi = src_modules
    plan = plan_node(single.SingleNode, _fields(), target, libraries)
    plan.path.write_text("# mine\n")

    with pytest.raises(FileExistsError):
        write_node(plan, dst_library)
    assert plan.path.read_text() == "# mine\n"


# ── linked registration ─────────────────────────────────────────────────────


def test_the_write_unions_additions_and_keeps_existing_entries(
    src_modules, target, src_libraries, dst_library, dst_identity
):
    single, _multi = src_modules
    plan = plan_node(single.SingleNode, _fields(), target, src_libraries)

    write_node(plan, dst_library)

    on_disk = read_haybale_toml(Path(dst_identity.folder_path))["linked_libraries"]
    assert on_disk == ["haybale_kept", "haybale_src"]
    # Refreshed in place, before the watcher sees the .py.
    assert dst_library.identity.linked_libraries == ["haybale_kept", "haybale_src"]


def test_union_adds_only_what_is_missing(packages):
    _src, dst = packages
    assert union_linked_libraries(dst, ["haybale_kept", "haybale_new", "haybale_new"]) == ["haybale_new"]
    assert read_haybale_toml(dst)["linked_libraries"] == ["haybale_kept", "haybale_new"]
    assert union_linked_libraries(dst, ["haybale_kept"]) == []


# ── the registration watch ──────────────────────────────────────────────────


def _watched_write(registry, ledger, module_name, registry_key, write, event, timeout_s=30.0):
    async def _go():
        with RegistrationWatch(registry, ledger, module_name, registry_key) as watch:
            write()
            thread = _dispatch_later(registry, event) if event is not None else None
            outcome = await watch.result(timeout_s)
        if thread is not None:
            thread.join()
        return outcome

    return asyncio.run(_go())


def test_a_good_file_is_reported_added(src_modules, target, libraries, dst_library, dst_identity):
    single, _multi = src_modules
    plan = plan_node(single.SingleNode, _fields(), target, libraries)
    registry = NodeRegistry()

    outcome = _watched_write(
        registry,
        ErrorLedger(),
        plan.module_name,
        plan.registry_key,
        lambda: write_node(plan, dst_library),
        _event(plan.path, dst_identity),
    )

    assert outcome.status == "added"
    assert outcome.registry_key == "dst:node:BlurNode"


def test_a_file_whose_import_raises_is_reported_failed_with_the_ledger_entry(
    dst_library, dst_identity, monkeypatch
):
    from haywire.core.di import context as di_context

    # The registry logs through the ambient ledger; give it a fresh one.
    ledger = ErrorLedger()
    monkeypatch.setattr(di_context, "_error_ledger", ledger)
    path = Path(dst_identity.folder_path) / "nodes" / "broken.py"
    registry = NodeRegistry()

    outcome = _watched_write(
        registry,
        ledger,
        "haybale_dst.nodes.broken",
        None,
        lambda: path.write_text(BROKEN),
        _event(path, dst_identity),
    )

    assert outcome.status == "failed"
    assert outcome.errors
    assert outcome.errors[0].module_name == "haybale_dst.nodes.broken"
    assert path.exists(), "a failed file stays on disk"
